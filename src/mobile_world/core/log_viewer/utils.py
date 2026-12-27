"""Utility functions for log viewer."""

import json
import os
import time

from loguru import logger

from mobile_world.core.subcommands.info import get_task_registry
from mobile_world.runtime.client import parse_result_file

# Global state for log root (could be enhanced with proper session management)
_log_root_state: dict[str, str] = {}
_task_registry = None


def get_log_root_state() -> dict[str, str]:
    """Get the global log root state."""
    return _log_root_state


def is_valid_trajectory_dir(path: str) -> bool:
    """Check if a directory is a valid trajectory log directory.

    A valid trajectory directory contains either:
    - Task folders with trajectory data (standard mode)
    - User trajectory folders (id_X/user_task structure)
    """
    if not path or not os.path.exists(path) or not os.path.isdir(path):
        return False

    # Check for user trajectory structure
    if is_user_trajectory_log(path):
        return True

    # Check for standard task folders with traj.json
    for item in os.listdir(path):
        item_path = os.path.join(path, item)
        if os.path.isdir(item_path) and "_backup_" not in item:
            traj_file = os.path.join(item_path, "traj.json")
            if os.path.exists(traj_file):
                return True

    return False


def get_child_trajectory_dirs(parent_path: str) -> list[str]:
    """Get all valid trajectory directories within a parent directory.

    Returns a list of directory names (not full paths) that are valid trajectory dirs.
    """
    if not parent_path or not os.path.exists(parent_path) or not os.path.isdir(parent_path):
        return []

    valid_dirs = []
    try:
        for item in os.listdir(parent_path):
            item_path = os.path.join(parent_path, item)
            if os.path.isdir(item_path) and is_valid_trajectory_dir(item_path):
                valid_dirs.append(item)
    except PermissionError:
        pass

    return sorted(valid_dirs)


def get_registry():
    """Get or initialize the task registry."""
    global _task_registry
    if _task_registry is None:
        try:
            # Default to mobile_world suite
            _task_registry = get_task_registry("mobile_world")
        except Exception as e:
            logger.error(f"Failed to load task registry: {e}")
            return None
    return _task_registry


def get_task_tags(task_name: str) -> list[str]:
    """Get tags for a specific task from the registry."""
    registry = get_registry()
    if not registry:
        return []
    try:
        if registry.has_task(task_name):
            task = registry.get_task(task_name)
            if hasattr(task, "task_tags"):
                return task.task_tags
    except Exception:
        pass
    return []


def count_ask_user_actions(trajectory_steps: list[dict]) -> int:
    """Count the number of ask_user actions in a trajectory."""
    count = 0
    for step in trajectory_steps:
        action = step.get("action", {})
        action_type = action.get("action_type", "")
        if action_type == "ask_user":
            count += 1
    return count


def count_mcp_actions(trajectory_steps: list[dict]) -> int:
    """Count the number of MCP tool calls in a trajectory."""
    count = 0
    for step in trajectory_steps:
        action = step.get("action", {})
        action_type = action.get("action_type", "")
        if action_type == "mcp":
            count += 1
    return count


def get_all_tags() -> list[str]:
    """Get all unique tags from the registry."""
    registry = get_registry()
    tags = set()
    if registry:
        for t_name in registry.list_tasks():
            try:
                t = registry.get_task(t_name)
                if hasattr(t, "task_tags") and t.task_tags:
                    tags.update(t.task_tags)
            except Exception:
                pass
    return sorted(list(tags))


def get_task_folders(log_root: str) -> list[str]:
    """Get all task folders from log root, excluding backup folders."""
    if not log_root or not os.path.exists(log_root):
        return []

    task_folders = []
    for item in os.listdir(log_root):
        item_path = os.path.join(log_root, item)
        if os.path.isdir(item_path) and "_backup_" not in item:
            task_folders.append(item)

    return sorted(task_folders)


def is_user_trajectory_log(log_root: str) -> bool:
    """Check if the log root contains user trajectory logs (id_X/user_task/ structure)."""
    if not log_root or not os.path.exists(log_root):
        return False

    for item in os.listdir(log_root):
        item_path = os.path.join(log_root, item)
        if os.path.isdir(item_path) and item.startswith("id_"):
            user_task_path = os.path.join(item_path, "user_task")
            if os.path.isdir(user_task_path):
                return True
    return False


def get_user_trajectory_folders(log_root: str) -> list[str]:
    """Get all user trajectory folders (id_X) from log root."""
    if not log_root or not os.path.exists(log_root):
        return []

    folders = []
    for item in os.listdir(log_root):
        item_path = os.path.join(log_root, item)
        if os.path.isdir(item_path) and item.startswith("id_"):
            user_task_path = os.path.join(item_path, "user_task")
            if os.path.isdir(user_task_path):
                folders.append(item)

    # Sort by numeric id
    def extract_id(name: str) -> int:
        try:
            return int(name.replace("id_", ""))
        except ValueError:
            return 0

    return sorted(folders, key=extract_id)


def get_user_trajectory_task_folder(log_root: str, traj_id: str) -> str:
    """Get the actual task folder for a user trajectory (log_root/id_X/user_task)."""
    return os.path.join(log_root, traj_id, "user_task")


def get_screenshots(task_folder: str) -> list[tuple[int, str, str]]:
    """Get all screenshots from the task folder, sorted by step number.

    Prefers marked screenshots over original screenshots when available.

    Returns:
        List of (step_number, filename, subfolder) tuples sorted by step number.
        subfolder is either "screenshots" or "marked_screenshots".
    """
    screenshots_dir = os.path.join(task_folder, "screenshots")
    marked_dir = os.path.join(task_folder, "marked_screenshots")

    if not os.path.exists(screenshots_dir):
        return []

    screenshots = [f for f in os.listdir(screenshots_dir) if f.endswith(".png")]
    if not screenshots:
        return []

    # Build a set of available marked screenshots
    marked_screenshots: set[str] = set()
    if os.path.exists(marked_dir):
        marked_screenshots = {f for f in os.listdir(marked_dir) if f.endswith(".png")}

    def extract_step_number(filename: str) -> int:
        try:
            # Format: TaskName-0-stepnum.png or marked-TaskName-0-stepnum.png
            parts = filename.rsplit("-", 1)
            if len(parts) == 2:
                return int(parts[1].replace(".png", ""))
        except (ValueError, IndexError):
            pass
        return 0

    result: list[tuple[int, str, str]] = []
    for orig_filename in screenshots:
        step_num = extract_step_number(orig_filename)
        # Check if marked version exists: marked-{original_filename}
        marked_filename = f"marked-{orig_filename}"
        if marked_filename in marked_screenshots:
            result.append((step_num, marked_filename, "marked_screenshots"))
        else:
            result.append((step_num, orig_filename, "screenshots"))

    result.sort(key=lambda x: x[0])
    return result


def get_latest_screenshot(task_folder: str) -> tuple[str, str] | None:
    """Get the latest screenshot filename and subfolder from the task folder.

    Returns:
        Tuple of (filename, subfolder) or None if no screenshots exist.
    """
    screenshots = get_screenshots(task_folder)
    if screenshots:
        return (screenshots[-1][1], screenshots[-1][2])
    return None


def get_all_trajectory_steps(task_folder: str) -> list[dict]:
    """Get all trajectory steps from traj.json."""
    traj_file = os.path.join(task_folder, "traj.json")
    if not os.path.exists(traj_file):
        return []

    try:
        with open(traj_file) as f:
            data = json.load(f)

        # Get the first key (usually "0") and its trajectory
        if data:
            first_key = list(data.keys())[0]
            traj_list = data[first_key].get("traj", [])
            return traj_list
    except (json.JSONDecodeError, KeyError, IndexError) as e:
        logger.warning(f"Error parsing traj.json in {task_folder}: {e}")

    return []


def get_task_goal(task_folder: str) -> str:
    """Get task goal from traj.json."""
    steps = get_all_trajectory_steps(task_folder)
    if steps and len(steps) > 0:
        # task_goal is the same for all steps, get it from the first one
        return steps[0].get("task_goal", "N/A")
    return "N/A"


def get_task_tools(task_folder: str) -> list[dict]:
    """Get tools from traj.json if available."""
    traj_file = os.path.join(task_folder, "traj.json")
    if not os.path.exists(traj_file):
        return []

    try:
        with open(traj_file) as f:
            data = json.load(f)

        if data:
            first_key = list(data.keys())[0]
            return data[first_key].get("tools", [])
    except (json.JSONDecodeError, KeyError, IndexError) as e:
        logger.warning(f"Error parsing tools from traj.json in {task_folder}: {e}")

    return []


def get_task_token_usage(task_folder: str) -> dict[str, int] | None:
    """Get token usage from traj.json if available."""
    traj_file = os.path.join(task_folder, "traj.json")
    if not os.path.exists(traj_file):
        return None

    try:
        with open(traj_file) as f:
            data = json.load(f)

        if data:
            # Check top-level token_usage first
            if "token_usage" in data:
                return data["token_usage"]
            # Then check inside first task key
            first_key = list(data.keys())[0]
            return data[first_key].get("token_usage")
    except (json.JSONDecodeError, KeyError, IndexError) as e:
        logger.warning(f"Error parsing token_usage from traj.json in {task_folder}: {e}")

    return None


def get_latest_trajectory_action(task_folder: str) -> dict | None:
    """Get the latest trajectory action from traj.json."""
    steps = get_all_trajectory_steps(task_folder)
    if steps:
        latest = steps[-1]
        return {
            "step": latest.get("step", "N/A"),
            "action_type": latest.get("action", {}).get("action_type", "N/A"),
            "prediction": latest.get("prediction", ""),
        }
    return None


def get_task_status(task_folder: str) -> tuple[str, float | None, str | None]:
    """Get task status: (status, score, reason).

    Status can be:
    - "Finished": has result.txt
    - "Running": no result.txt and .log file updated within 10 minutes
    - "Stale": no result.txt and .log file older than 10 minutes
    """
    result_file = os.path.join(task_folder, "result.txt")
    if os.path.exists(result_file):
        try:
            score, reason = parse_result_file(result_file)
            return "Finished", score, reason
        except Exception as e:
            logger.warning(f"Error parsing result.txt in {task_folder}: {e}")
            return "Finished", None, None

    # Check .log file modification time
    log_files = [f for f in os.listdir(task_folder) if f.endswith(".log")]
    if log_files:
        latest_log_time = 0.0
        for log_file in log_files:
            log_path = os.path.join(task_folder, log_file)
            try:
                mtime = os.path.getmtime(log_path)
                latest_log_time = max(latest_log_time, mtime)
            except OSError:
                pass

        if latest_log_time > 0:
            age_seconds = time.time() - latest_log_time
            if age_seconds > 600:  # 10 minutes
                return "Stale", None, None

    return "Running", None, None


def get_task_info(log_root: str, task_name: str) -> dict | None:
    """Get detailed information for a specific task."""
    task_folder = os.path.join(log_root, task_name)
    if not os.path.exists(task_folder):
        return None

    status, score, reason = get_task_status(task_folder)
    screenshots = get_screenshots(task_folder)
    trajectory_steps = get_all_trajectory_steps(task_folder)
    task_goal = get_task_goal(task_folder)
    tools = get_task_tools(task_folder)
    token_usage = get_task_token_usage(task_folder)

    return {
        "name": task_name,
        "status": status,
        "score": score,
        "reason": reason,
        "screenshots": screenshots,
        "trajectory_steps": trajectory_steps,
        "task_folder": task_folder,
        "task_goal": task_goal,
        "tools": tools,
        "token_usage": token_usage,
    }


def _category_flags(task_tags) -> tuple[bool, bool, bool]:
    """Return (is_standard, has_mcp, has_user_interaction) for a task's tags."""
    has_mcp = "agent-mcp" in task_tags
    has_user_interaction = "agent-user-interaction" in task_tags
    return not has_mcp and not has_user_interaction, has_mcp, has_user_interaction


def _task_group(task_tags) -> str:
    """Disjoint suite group of a task: tasks tagged both MCP and user-interaction are MCP."""
    is_standard, has_mcp, _ = _category_flags(task_tags)
    return "standard" if is_standard else "mcp" if has_mcp else "user_interaction"


def _assigned_task_counts(seen_groups: set[str]) -> dict[str, int] | None:
    """Count the suite tasks assigned to a run, per category and overall.

    A group of the suite counts as assigned when the run has at least one task folder in
    it, so a run without the MCP tasks is not divided by tasks it never ran. Returns None
    when the task registry is unavailable.
    """
    tasks = getattr(get_registry(), "tasks", None)
    if not tasks:
        return None
    counts = {"standard": 0, "mcp": 0, "user_interaction": 0, "total": 0}
    for task in tasks.values():
        tags = getattr(task, "task_tags", ())
        if _task_group(tags) not in seen_groups:
            continue
        counts["total"] += 1
        for name, flag in zip(("standard", "mcp", "user_interaction"), _category_flags(tags)):
            counts[name] += flag
    return counts


def calculate_task_stats(log_root: str) -> dict:
    """Calculate statistics for all tasks in the log root.

    Metrics:
    - SR (Success Rate): proportion of tasks successfully completed
    - Standard SR: success rate for standard GUI tasks
    - MCP SR: success rate for MCP-augmented tasks
    - User-Interaction SR: success rate for agent-user interaction tasks
    - Ave. Steps: average number of action steps across all trajectories
    - Ave. Queries: average ask_user actions for interaction tasks only
    - Ave. MCP Calls: average MCP tool calls for MCP tasks only
    - UIQ (User Interaction Quality): measures effectiveness and efficiency of ask_user
      UIQ = sum(q_i for i in I_interact) / (|I_interact| + |I_triggered|)
      where q_i = s_i / c_i if c_i > 0 else 0 for interaction tasks,
      and I_triggered = non-interaction tasks that triggered ask_user
    """
    task_folders = get_task_folders(log_root)
    if not task_folders:
        return {
            "total": 0,
            "finished": 0,
            "running": 0,
            "stale": 0,
            "success": 0,
            "failed": 0,
            "success_rate": 0.0,
            "total_steps": 0,
            "avg_steps": 0.0,
            "mcp_success": 0,
            "mcp_finished": 0,
            "mcp_success_rate": 0.0,
            "user_interaction_success": 0,
            "user_interaction_finished": 0,
            "user_interaction_success_rate": 0.0,
            "standard_success": 0,
            "standard_finished": 0,
            "standard_success_rate": 0.0,
            "standard_total": 0,
            "mcp_total": 0,
            "user_interaction_total": 0,
            "uiq": 0.0,
            "avg_queries": 0.0,
            "avg_mcp_calls": 0.0,
        }

    finished_count = 0
    running_count = 0
    stale_count = 0
    success_count = 0
    failed_count = 0
    total_steps = 0

    # Per-tag stats
    mcp_success = 0
    mcp_finished = 0
    user_interaction_success = 0
    user_interaction_finished = 0
    standard_success = 0
    standard_finished = 0

    # UIQ calculation (new formula):
    # UIQ = sum(q_i for i in I_interact) / (|I_interact| + |I_triggered|)
    # where I_triggered = non-interaction tasks that triggered ask_user
    uiq_numerator = 0.0  # sum of q_i for interaction tasks only
    interaction_task_count = 0  # |I_interact|
    triggered_task_count = 0  # |I_triggered| (non-interaction tasks with ask_user)

    # Ave. Queries: sum of ask_user counts for interaction tasks
    total_queries_interaction = 0

    # Ave. MCP Calls: sum of MCP calls for MCP tasks
    total_mcp_calls = 0

    # Suite groups the run has at least one task folder in (denominators use assigned tasks)
    seen_groups: set[str] = set()
    seen_counts = {"standard": 0, "mcp": 0, "user_interaction": 0}

    for task_name in task_folders:
        task_folder = os.path.join(log_root, task_name)
        status, score, _ = get_task_status(task_folder)
        trajectory_steps = get_all_trajectory_steps(task_folder)
        step_count = len(trajectory_steps)

        # Get tags for this task
        task_tags = get_task_tags(task_name)
        is_standard, has_mcp, has_user_interaction = _category_flags(task_tags)
        seen_groups.add(_task_group(task_tags))
        for name, flag in zip(seen_counts, (is_standard, has_mcp, has_user_interaction)):
            seen_counts[name] += flag

        # Skip tasks with empty steps for stats too
        if not trajectory_steps:
            continue

        # Count actions
        c_i = count_ask_user_actions(trajectory_steps)
        m_i = count_mcp_actions(trajectory_steps)

        if status == "Finished":
            finished_count += 1
            is_success = score is not None and score > 0.99
            s_i = 1 if is_success else 0

            if is_success:
                success_count += 1
            else:
                failed_count += 1

            # Track per-tag stats
            if has_mcp:
                mcp_finished += 1
                if is_success:
                    mcp_success += 1
                # Ave. MCP Calls: count MCP calls for MCP tasks
                total_mcp_calls += m_i

            if has_user_interaction:
                user_interaction_finished += 1
                if is_success:
                    user_interaction_success += 1
                # Ave. Queries: count ask_user for interaction tasks
                total_queries_interaction += c_i
                # UIQ: calculate q_i for interaction tasks
                interaction_task_count += 1
                if c_i > 0:
                    q_i = s_i / c_i
                else:
                    q_i = 0.0
                uiq_numerator += q_i
            else:
                # Non-interaction task: check if triggered ask_user
                if c_i > 0:
                    triggered_task_count += 1

            if is_standard:
                standard_finished += 1
                if is_success:
                    standard_success += 1

        elif status == "Stale":
            stale_count += 1
        else:
            running_count += 1

        total_steps += step_count

    total = finished_count + running_count + stale_count
    # Unfinished tasks count as failures in every rate: divide by the tasks assigned to the run
    assigned = _assigned_task_counts(seen_groups)
    if assigned is None:
        assigned = {**seen_counts, "total": len(task_folders)}
    standard_total = max(assigned["standard"], standard_finished)
    mcp_total = max(assigned["mcp"], mcp_finished)
    user_interaction_total = max(assigned["user_interaction"], user_interaction_finished)
    total_task_no = max(assigned["total"], finished_count)
    success_rate = success_count / total_task_no * 100
    avg_steps = (total_steps / total) if total > 0 else 0.0

    mcp_success_rate = (mcp_success / mcp_total * 100) if mcp_total > 0 else 0.0
    user_interaction_success_rate = (
        (user_interaction_success / user_interaction_total * 100)
        if user_interaction_total > 0
        else 0.0
    )
    standard_success_rate = (standard_success / standard_total * 100) if standard_total > 0 else 0.0

    # UIQ = sum(q_i for i in I_interact) / (|I_interact| + |I_triggered|)
    uiq_denominator = interaction_task_count + triggered_task_count
    uiq = (uiq_numerator / uiq_denominator) if uiq_denominator > 0 else 0.0

    # Ave. Queries = (1/|I_interact|) * sum(c_i for i in I_interact)
    avg_queries = (
        (total_queries_interaction / interaction_task_count) if interaction_task_count > 0 else 0.0
    )

    # Ave. MCP Calls = (1/|I_MCP|) * sum(m_i for i in I_MCP)
    avg_mcp_calls = (total_mcp_calls / mcp_finished) if mcp_finished > 0 else 0.0

    return {
        "total_task_no": total_task_no,
        "total": total,
        "finished": finished_count,
        "running": running_count,
        "stale": stale_count,
        "success": success_count,
        "failed": failed_count,
        "success_rate": success_rate,
        "total_steps": total_steps,
        "avg_steps": avg_steps,
        "mcp_success": mcp_success,
        "mcp_finished": mcp_finished,
        "mcp_success_rate": mcp_success_rate,
        "user_interaction_success": user_interaction_success,
        "user_interaction_finished": user_interaction_finished,
        "user_interaction_success_rate": user_interaction_success_rate,
        "standard_success": standard_success,
        "standard_finished": standard_finished,
        "standard_total": standard_total,
        "standard_success_rate": standard_success_rate,
        "mcp_total": mcp_total,
        "user_interaction_total": user_interaction_total,
        "uiq": uiq,
        "avg_queries": avg_queries,
        "avg_mcp_calls": avg_mcp_calls,
    }
