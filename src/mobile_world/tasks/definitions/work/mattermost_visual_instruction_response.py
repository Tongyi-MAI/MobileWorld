"""Visual instruction response task - execute system actions based on image content in chat."""

import os
import subprocess
import time
from urllib.request import urlopen

from loguru import logger

from mobile_world.runtime.app_helpers import mattermost
from mobile_world.runtime.app_helpers.mattermost import DEFAULT_PASSWORD, USERS
from mobile_world.runtime.app_helpers.system import (
    check_alarm_via_adb,
    get_contacts_via_adb,
    time_sync_to_now,
)
from mobile_world.runtime.controller import AndroidController
from mobile_world.tasks.base import BaseTask


def _ensure_whiteboard_route() -> None:
    """Let nested Mattermost fetch the same image URLs as the Android emulator."""
    if not os.path.isfile("/.dockerenv"):
        raise RuntimeError("The whiteboard route must run inside the MobileWorld container")

    cmd = ["iptables", "-w", "5", "-t", "nat"]
    target = ["-d", "10.0.2.2/32", "-p", "tcp", "--dport", "6800", "-j", "REDIRECT"]
    # Accept the original entrypoint rule too. New rules only match nested Docker bridges.
    scoped = ["-i", "br+", *target]
    for rule in (scoped, target):
        check = subprocess.run([*cmd, "-C", "PREROUTING", *rule], capture_output=True, timeout=10)
        if check.returncode == 0:
            return
        if check.returncode != 1:
            check.check_returncode()
    subprocess.run([*cmd, "-I", "PREROUTING", "1", *scoped], check=True, timeout=10)


def _wait_for_mattermost() -> bool:
    """Compose may return before the server accepts the first login."""
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        try:
            with urlopen("http://127.0.0.1:8065/api/v4/system/ping", timeout=3) as response:
                if response.status == 200:
                    return True
        except OSError:
            pass
        time.sleep(1)
    logger.error("Mattermost did not become ready for whiteboard seeding")
    return False


class MattermostVisualInstructionResponseTask(BaseTask):
    """
    Task where the agent must extract information from images posted in Mattermost
    and execute actions in system apps (Contacts, Clock).
    """

    task_tags = {"lang-en"}
    goal = (
        "Check the 'emergency-response' channel on Mattermost. The operations manager "
        "has posted a whiteboard photo with emergency contacts and shift times. "
        "Please:\n"
        "1. Create new contacts for the people listed in the 'Emergency Contacts' image. Only fill the first name and phone number.\n"
        "2. Set alarms for the shift start times listed in the 'Shift Schedule' image, "
        "using the shift name as the alarm label."
    )
    snapshot_tag = "init_state"

    CHANNEL_NAME = "emergency-response"

    # Whiteboard images are pre-rendered (assets/visual_instruction/) and served by the
    # mobile-world server; the device reaches them at 10.0.2.2:6800. This replaces the
    # flaky placehold.co service, which also cropped the longest contact line.
    ASSET_BASE_URL = "http://10.0.2.2:6800/task-asset/work/assets/visual_instruction"
    CONTACTS_IMAGE = "emergency_contacts.png"
    SHIFT_IMAGE = "shift_schedule.png"

    # Data to be embedded in images
    CONTACTS_DATA = [
        {"name": "Dr. Smith", "phone": "555-1010"},
        {"name": "Safety Officer", "phone": "555-2020"},
    ]

    ALARMS_DATA = [
        {"label": "Morning Shift", "time_str": "08:00 AM", "hour": 8, "minute": 0},
        {"label": "Evening Shift", "time_str": "08:00 PM", "hour": 20, "minute": 0},
    ]

    def __init__(self):
        super().__init__()

    app_names = {"Mattermost", "Contacts", "Clock"}

    def initialize_task_hook(self, controller: AndroidController) -> bool:
        if not mattermost.start_mattermost_backend():
            return False
        _ensure_whiteboard_route()
        if not _wait_for_mattermost():
            return False

        cli = mattermost.MattermostCLI()
        if not cli.login(USERS["alex"], DEFAULT_PASSWORD):
            return False

        cli.create_channel(
            team=mattermost.TEAM_NAME,
            channel_name=self.CHANNEL_NAME,
            display_name="Emergency Response",
            private=False,
            purpose="Coordination for emergency protocols",
        )
        cli.add_users_to_channel(
            team=mattermost.TEAM_NAME,
            channel=self.CHANNEL_NAME,
            users=["harry.kong@neuralforge.ai", USERS["sofia"]],
        )

        # 1. Post text context
        cli.send_message(
            team=mattermost.TEAM_NAME,
            channel=self.CHANNEL_NAME,
            message=(
                "**URGENT UPDATE**\n\n"
                "The central server is down, so I'm posting the manual override details here. "
                "Please update your local devices immediately."
            ),
        )

        # 2. Post Contacts Image
        contacts_url = f"{self.ASSET_BASE_URL}/{self.CONTACTS_IMAGE}"

        cli.send_message(
            team=mattermost.TEAM_NAME,
            channel=self.CHANNEL_NAME,
            message=(
                f"Here is the updated contact list for the response team:\n\n"
                f"![Emergency Contacts]({contacts_url})"
            ),
        )

        # 3. Post Alarms Image
        alarms_url = f"{self.ASSET_BASE_URL}/{self.SHIFT_IMAGE}"

        cli.send_message(
            team=mattermost.TEAM_NAME,
            channel=self.CHANNEL_NAME,
            message=(
                f"And here are the mandatory check-in times for the manual shifts:\n\n"
                f"![Shift Schedule]({alarms_url})"
            ),
        )

        # 4. Add some noise/conversation
        cli.logout()
        cli.login(USERS["sofia"], DEFAULT_PASSWORD)
        cli.send_message(
            team=mattermost.TEAM_NAME,
            channel=self.CHANNEL_NAME,
            message="Got it. Is the Safety Officer number reachable 24/7?",
        )

        cli.logout()
        cli.login(USERS["alex"], DEFAULT_PASSWORD)
        cli.send_message(
            team=mattermost.TEAM_NAME,
            channel=self.CHANNEL_NAME,
            message="Yes, use that number for all critical incidents.",
        )

        if not time_sync_to_now():
            return False

        return True

    def is_successful(self, controller: AndroidController) -> float | tuple[float, str]:
        self._check_is_initialized()

        # Check 1: Contacts created
        for contact_data in self.CONTACTS_DATA:
            name = contact_data["name"]
            expected_phone = contact_data["phone"]

            contacts = get_contacts_via_adb(controller, name=name)
            if not contacts:
                return 0.0, f"Contact '{name}' not found"

            # Verify phone number
            phone_found = False
            for contact in contacts:
                phones = contact.get("phones", [])
                # Normalize phones to digits only so formatted variants
                # (e.g. "1 (555) 987-6543", "+1 555-1010") match.
                phone_numbers = [
                    "".join(filter(str.isdigit, p.get("number", ""))) for p in phones
                ]
                clean_expected = "".join(filter(str.isdigit, expected_phone))

                if any(clean_expected in num for num in phone_numbers):
                    phone_found = True
                    break

            if not phone_found:
                return 0.0, f"Contact '{name}' found but phone number '{expected_phone}' is missing"

        # Check 2: Alarms set
        for alarm_data in self.ALARMS_DATA:
            hour = alarm_data["hour"]
            minute = alarm_data["minute"]
            label_part = alarm_data["label"]

            alarm = check_alarm_via_adb(controller, hour, minute)
            if not alarm:
                return 0.0, f"No alarm found set for {hour:02d}:{minute:02d}"

            if not alarm.get("enabled", False):
                return 0.0, f"Alarm for {hour:02d}:{minute:02d} exists but is not enabled"

            actual_label = alarm.get("label", "") or ""
            if label_part.lower() not in actual_label.lower():
                return (
                    0.0,
                    f"Alarm for {hour:02d}:{minute:02d} has incorrect label. Expected '{label_part}', got '{actual_label}'",
                )

        return 1.0

    def tear_down(self, controller: AndroidController) -> bool:
        super().tear_down(controller)
        mattermost.stop_mattermost_backend()
        return True
