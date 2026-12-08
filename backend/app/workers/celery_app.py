from celery import Celery
from celery.schedules import crontab

from app.core.config import get_settings

celery = Celery("studio", broker=get_settings().redis_url, backend=get_settings().redis_url,
                include=["app.workers.tasks"])
celery.conf.update(
    task_acks_late=True,                 # re-deliver if a worker dies mid-task
    worker_prefetch_multiplier=1,
    task_routes={
        "app.workers.tasks.run_item": {"queue": "agents"},
        "app.workers.tasks.resume_item": {"queue": "agents"},
        "app.workers.tasks.start_run": {"queue": "agents"},
        "app.workers.tasks.dispatch_due_posts": {"queue": "publish"},
        "app.workers.tasks.publish_queued_job": {"queue": "publish"},
        "app.workers.tasks.sync_metrics": {"queue": "sync"},
        "app.workers.tasks.autopilot_all": {"queue": "sync"},
        "app.workers.tasks.grow_all": {"queue": "sync"},
        "app.workers.tasks.automation_now": {"queue": "sync"},
        "app.workers.tasks.music_starter_pack": {"queue": "sync"},
        "app.workers.tasks.make_clips": {"queue": "agents"},
        "app.workers.tasks.heartbeat": {"queue": "sync"},
        "app.workers.tasks.daily_digest": {"queue": "sync"},
    },
    beat_schedule={
        "dispatch-due-posts": {"task": "app.workers.tasks.dispatch_due_posts", "schedule": 60.0},
        "sync-metrics": {"task": "app.workers.tasks.sync_metrics", "schedule": crontab(minute=17, hour="*/3")},
        # Automation agents (app/automation/)
        "autopilot": {"task": "app.workers.tasks.autopilot_all", "schedule": crontab(minute="*/30")},
        "heartbeat-sync": {"task": "app.workers.tasks.heartbeat", "schedule": 60.0, "args": ("sync",)},
        "heartbeat-agents": {"task": "app.workers.tasks.heartbeat", "schedule": 120.0, "args": ("agents",),
                             "options": {"queue": "agents"}},
        "daily-digest": {"task": "app.workers.tasks.daily_digest", "schedule": crontab(minute=0)},
        "analyst-distributor": {"task": "app.workers.tasks.grow_all", "schedule": crontab(minute=41, hour="*/6")},
    },
    timezone="UTC",
)
