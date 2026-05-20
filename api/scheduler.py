"""
后台定时调度器 — 每天 13:00 (Asia/Shanghai) 自动触发 Excel 导入。
FastAPI lifespan（api.app）在应用启动时调用 start_scheduler()，
在应用关闭时调用 stop_scheduler()。
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone, timedelta

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from api.excel_importer import scan_and_import

log = logging.getLogger("ess.scheduler")
_scheduler: AsyncIOScheduler | None = None          # 全局单例，避免重复创建
_last_run: dict = {"ran_at": None, "result": None}  # 记录最近一次执行时间与结果


async def _job():
    """APScheduler 触发的异步任务：强制重新导入最新文件，清除旧运营数据。"""
    log.info("Scheduled import job starting (force=True)…")
    try:
        result = await scan_and_import(force=True)            # 每次强制清理旧数据并重新导入
        _last_run["ran_at"] = datetime.now().isoformat(timespec="seconds")
        _last_run["result"] = result
        log.info("Scheduled import done: %s", result)
    except Exception as exc:
        log.exception("Scheduled import failed: %s", exc)
        _last_run["ran_at"] = datetime.now().isoformat(timespec="seconds")
        _last_run["result"] = {"error": str(exc)}  # 记录错误信息，不抛出，避免调度器崩溃


def start_scheduler():
    """创建并启动 AsyncIOScheduler 单例，若已启动则直接返回现有实例。"""
    global _scheduler
    if _scheduler is not None:
        return _scheduler                   # 防止重复启动
    _scheduler = AsyncIOScheduler(timezone="Asia/Shanghai")
    _scheduler.add_job(
        _job,
        trigger=CronTrigger(hour=13, minute=0),  # 每天 13:00 触发
        id="daily_excel_import",
        replace_existing=True,              # 热重载时覆盖旧 job
    )
    _scheduler.start()
    log.info("Scheduler started (daily 13:00 Asia/Shanghai)")

    # 启动补跑：若今天 13:00 已过且本次进程尚未跑过，立即补跑一次
    import zoneinfo
    tz = zoneinfo.ZoneInfo("Asia/Shanghai")
    now_local = datetime.now(tz)
    today_13 = now_local.replace(hour=13, minute=0, second=0, microsecond=0)
    if now_local >= today_13 and _last_run["ran_at"] is None:
        log.info("Startup catch-up: 13:00 already passed, triggering import now…")
        asyncio.ensure_future(_job())

    return _scheduler


def stop_scheduler():
    """优雅停止调度器（不等待正在执行的 job 完成）。"""
    global _scheduler
    if _scheduler:
        _scheduler.shutdown(wait=False)
        _scheduler = None


def last_run_info() -> dict:
    """返回最近一次调度执行的时间戳与结果（供 /api/import-status 接口使用）。"""
    return dict(_last_run)
