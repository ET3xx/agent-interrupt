#!/usr/bin/env python3
"""
agent_interrupt.py — 工具边界检查中断 + 三态恢复

用法:
  set-interrupt <reason>     设置中断信号（用户发"暂停"时触发）
  check                      检查是否被中断（返回 exit 0=中断 / 1=正常）
  show-state                 显示当前中断状态和快照摘要
  resume                     清除中断标志，恢复执行
  redirect <new-instruction> 清除中断标志，记录新指令，重定向
  terminate                  清除中断标志，标记终止，保存状态
  snapshot                   创建状态快照（工具调用前自动调用）
  list-snapshots              列出所有快照

设计原则:
  - 中断标志用文件系统原子操作（mkdir 创建锁目录）
  - 快照存 JSON，含对话历史摘要、工具调用栈、沙箱状态
  - 恢复时读快照重建上下文
"""

import json
import os
import time
import sys
from pathlib import Path

# 中断锁目录（原子创建：mkdir 已存在则失败）
INTERRUPT_DIR = Path(os.environ.get("AGENT_INTERRUPT_DIR", "/tmp/agent-interrupt"))
SNAPSHOT_DIR = Path(os.environ.get("AGENT_SNAPSHOT_DIR", "/tmp/agent-snapshots"))

INTERRUPT_FILE = INTERRUPT_DIR / "interrupt.json"
STATE_FILE = INTERRUPT_DIR / "state.json"
SNAPSHOT_INDEX = SNAPSHOT_DIR / "index.json"


def _atomic_mkdir(path: Path) -> bool:
    """原子创建目录：成功返回 True，已存在返回 False。"""
    try:
        path.mkdir(parents=True, exist_ok=False)
        return True
    except FileExistsError:
        return False


def _write_json(path: Path, data: dict):
    """原子写 JSON：先写临时文件再 rename。"""
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.rename(path)


def cmd_set_interrupt(reason: str):
    """设置中断信号。"""
    INTERRUPT_DIR.mkdir(parents=True, exist_ok=True)
    _write_json(INTERRUPT_FILE, {
        "interrupted": True,
        "reason": reason,
        "timestamp": time.time(),
        "timestamp_str": time.strftime("%Y-%m-%d %H:%M:%S"),
    })
    # 同时创建快照
    cmd_snapshot()
    print(f"[INTERRUPT] 已设置中断信号: {reason}")
    print(f"[INTERRUPT] 快照已创建，请查看 show-state 了解当前状态")


def cmd_check() -> int:
    """检查是否被中断。exit 0=中断，exit 1=正常。"""
    if INTERRUPT_FILE.exists():
        data = json.loads(INTERRUPT_FILE.read_text(encoding="utf-8"))
        if data.get("interrupted"):
            print(json.dumps(data, ensure_ascii=False))
            return 0
    print(json.dumps({"interrupted": False}, ensure_ascii=False))
    return 1


def cmd_show_state():
    """显示当前中断状态和快照摘要。"""
    print("=== 中断状态 ===")
    if INTERRUPT_FILE.exists():
        data = json.loads(INTERRUPT_FILE.read_text(encoding="utf-8"))
        print(f"  中断: 是")
        print(f"  原因: {data.get('reason', 'N/A')}")
        print(f"  时间: {data.get('timestamp_str', 'N/A')}")
    else:
        print("  中断: 否")

    print("\n=== 最近快照 ===")
    if SNAPSHOT_INDEX.exists():
        index = json.loads(SNAPSHOT_INDEX.read_text(encoding="utf-8"))
        for snap in index[-3:]:
            print(f"  [{snap['id']}] {snap['timestamp_str']} - {snap['summary']}")
    else:
        print("  无快照")


def cmd_snapshot():
    """创建状态快照。由调用方提供上下文信息。"""
    SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)

    snap_id = f"snap-{int(time.time())}"
    snap_file = SNAPSHOT_DIR / f"{snap_id}.json"

    # 从环境变量或 stdin 读取上下文
    context = {}
    if os.environ.get("AGENT_SNAPSHOT_CONTEXT"):
        try:
            context = json.loads(os.environ["AGENT_SNAPSHOT_CONTEXT"])
        except json.JSONDecodeError:
            context = {"raw": os.environ["AGENT_SNAPSHOT_CONTEXT"]}

    snap_data = {
        "id": snap_id,
        "timestamp": time.time(),
        "timestamp_str": time.strftime("%Y-%m-%d %H:%M:%S"),
        "context": context,
        "summary": context.get("summary", "无摘要"),
    }

    _write_json(snap_file, snap_data)

    # 更新索引
    if SNAPSHOT_INDEX.exists():
        index = json.loads(SNAPSHOT_INDEX.read_text(encoding="utf-8"))
    else:
        index = []
    index.append({
        "id": snap_id,
        "timestamp_str": snap_data["timestamp_str"],
        "summary": snap_data["summary"],
    })
    _write_json(SNAPSHOT_INDEX, index)

    print(f"[SNAPSHOT] {snap_id} - {snap_data['summary']}")


def cmd_resume():
    """清除中断标志，恢复执行。"""
    if INTERRUPT_FILE.exists():
        INTERRUPT_FILE.unlink()
    print("[RESUME] 中断已清除，恢复执行")


def cmd_redirect(new_instruction: str):
    """清除中断标志，记录新指令，重定向。"""
    if INTERRUPT_FILE.exists():
        data = json.loads(INTERRUPT_FILE.read_text(encoding="utf-8"))
        data["redirect_instruction"] = new_instruction
        data["redirected"] = True
        data["redirect_time"] = time.time()
        _write_json(INTERRUPT_FILE, data)
        INTERRUPT_FILE.unlink()  # 清除中断标志
    # 记录重定向指令到独立文件
    redirect_file = INTERRUPT_DIR / "redirect.json"
    _write_json(redirect_file, {
        "instruction": new_instruction,
        "timestamp": time.time(),
        "timestamp_str": time.strftime("%Y-%m-%d %H:%M:%S"),
        "original_interrupt": data.get("reason", "N/A") if INTERRUPT_FILE.exists() else "N/A",
    })
    print(f"[REDIRECT] 已记录新指令: {new_instruction}")
    print(f"[REDIRECT] 恢复执行，将合并新指令到上下文")


def cmd_terminate():
    """清除中断标志，标记终止，保存状态。"""
    if INTERRUPT_FILE.exists():
        data = json.loads(INTERRUPT_FILE.read_text(encoding="utf-8"))
        data["terminated"] = True
        data["terminate_time"] = time.time()
        _write_json(INTERRUPT_DIR / "terminated.json", data)
        INTERRUPT_FILE.unlink()
    print("[TERMINATE] 已终止，状态已保存")


def cmd_list_snapshots():
    """列出所有快照。"""
    if SNAPSHOT_INDEX.exists():
        index = json.loads(SNAPSHOT_INDEX.read_text(encoding="utf-8"))
        for snap in index:
            print(f"  [{snap['id']}] {snap['timestamp_str']} - {snap['summary']}")
    else:
        print("  无快照")


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)

    cmd = sys.argv[1]

    if cmd == "set-interrupt" and len(sys.argv) >= 3:
        cmd_set_interrupt(sys.argv[2])
    elif cmd == "check":
        sys.exit(cmd_check())
    elif cmd == "show-state":
        cmd_show_state()
    elif cmd == "snapshot":
        cmd_snapshot()
    elif cmd == "resume":
        cmd_resume()
    elif cmd == "redirect" and len(sys.argv) >= 3:
        cmd_redirect(sys.argv[2])
    elif cmd == "terminate":
        cmd_terminate()
    elif cmd == "list-snapshots":
        cmd_list_snapshots()
    else:
        print(f"未知命令: {cmd}")
        print(__doc__)
        sys.exit(1)


if __name__ == "__main__":
    main()
