#!/usr/bin/env python3
"""
demo.py — agent-interrupt 使用示例

模拟一个 AI Agent 执行长任务，用户中途发「暂停」信号。
"""

import subprocess
import sys
import time
import os

SCRIPT = os.path.join(os.path.dirname(__file__), "agent_interrupt.py")


def run_agent_task():
    """模拟 Agent 执行长任务，每步工具调用前检查中断。"""
    steps = [
        "克隆代码仓库",
        "分析代码结构",
        "定位 bug",
        "修复代码",
        "运行测试",
        "提交 PR",
    ]

    for i, step in enumerate(steps):
        print(f"\n--- 步骤 {i+1}/{len(steps)}: {step} ---")

        # ★ 工具调用前检查中断
        result = subprocess.run(
            ["python3", SCRIPT, "check"],
            capture_output=True, text=True
        )

        if result.returncode == 0:
            # 被中断
            print("⚠️ 检测到中断信号，停止执行")
            subprocess.run(["python3", SCRIPT, "show-state"])
            print("\n请选择：")
            print("  A) 继续执行")
            print("  B) 修改方向（输入新指令）")
            print("  C) 终止并保存")

            choice = input("> ").strip().lower()

            if choice == "a":
                subprocess.run(["python3", SCRIPT, "resume"])
                print("继续执行...")
            elif choice == "b":
                new_instruction = input("新指令: ").strip()
                subprocess.run(["python3", SCRIPT, "redirect", new_instruction])
                print(f"已记录新指令: {new_instruction}")
                print("重新规划任务...")
            elif choice == "c":
                subprocess.run(["python3", SCRIPT, "terminate"])
                print("已终止，状态已保存")
                return
            else:
                print("无效选择，继续执行")
                subprocess.run(["python3", SCRIPT, "resume"])

        # 模拟工具执行
        print(f"执行: {step}...")
        time.sleep(1)

    print("\n✅ 任务完成")


if __name__ == "__main__":
    print("=== agent-interrupt 演示 ===")
    print("提示：在另一个终端运行 `python3 agent_interrupt.py set-interrupt \"测试\"` 可模拟用户中断")
    run_agent_task()
