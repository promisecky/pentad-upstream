"""调度器子进程测试用的假刷新链（必须可被 spawn 子进程导入）。"""

from __future__ import annotations

from typing import Any


def fake_chain(slot: str, messages: Any) -> None:
    messages.put(("ready",))
    messages.put(("stage", "unit", f"slot={slot}"))
    messages.put(("result", {"slot": slot, "ok": True}))
    messages.put(("end",))
    messages.close()
    messages.join_thread()


def failing_chain(slot: str, messages: Any) -> None:
    messages.put(("ready",))
    messages.put(("stage", "unit", "boom"))
    messages.put(("error", "boom", "traceback"))
    messages.put(("end",))
    messages.close()
    messages.join_thread()


def dying_chain(slot: str, messages: Any) -> None:
    """模拟导入/启动失败：未报到就退出。"""
    messages.close()
    messages.join_thread()


def scheduler_import_probe(slot: str, messages: Any) -> None:
    """验证 spawn 子进程能导入真实调度/刷新链模块（不真正跑链）。"""
    messages.put(("ready",))
    import pipelines.refresh.scheduler  # noqa: F401 - 生产子进程入口依赖这个导入

    messages.put(("result", {"slot": slot, "imported": True}))
    messages.put(("end",))
    messages.close()
    messages.join_thread()
