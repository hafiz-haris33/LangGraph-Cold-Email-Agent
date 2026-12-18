"""
scheduler.py
============
Weekly automation for the Leads Scraping & Cold Emailing Agent.
Uses APScheduler to trigger the agent Monday–Friday at 9 AM (PKT).

Usage:
    export SCHEDULED_NICHE="Restaurants"
    export SCHEDULED_LOCATION="Islamabad"
    python scheduler.py

The scheduler will:
  1. Run the agent each weekday at 9 AM Pakistan time
  2. Process leads for the configured niche/location
  3. Log all results to the console and scraped_data.xlsx
"""

import os
import logging
from datetime import datetime
from dotenv import load_dotenv

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)


def run_weekly_job():
    """
    The scheduled job that runs every weekday.
    Reads niche/location from environment or uses defaults.
    """
    niche = os.getenv("SCHEDULED_NICHE", "Restaurants")
    location = os.getenv("SCHEDULED_LOCATION", "Islamabad")
    max_leads = int(os.getenv("SCHEDULED_MAX_LEADS", "10"))
    delivery = os.getenv("SCHEDULED_DELIVERY", "preview").strip().lower()

    logger.info(f"{'=' * 60}")
    logger.info(
        f"Weekly Agent Job Started — {datetime.now().strftime('%A, %d %B %Y %H:%M')}"
    )
    logger.info(f"Niche: {niche} | Location: {location} | Delivery: {delivery}")
    logger.info(f"{'=' * 60}")

    try:
        # Import here to avoid circular import issues at module load time
        from graph import execute

        result = execute(
            niche=niche,
            location=location,
            delivery=delivery,
            max_leads=max_leads,
            thread_id=f"scheduled-{datetime.now().strftime('%Y%m%d')}",
        )

        logger.info("Agent logs:")
        for msg in result["logs"]:
            # Strip markdown formatting for plain log output
            clean_msg = msg.replace("**", "").replace("`", "")
            logger.info(f"  {clean_msg}")

        logger.info("✅ Weekly job finished. Review individual lead statuses.")

    except Exception as exc:
        logger.error(f"❌ Weekly job failed: {exc}", exc_info=True)


def main():
    """Set up and start the APScheduler."""
    scheduler = BlockingScheduler(timezone="Asia/Karachi")

    # Run every Monday–Friday at 9:00 AM PKT
    scheduler.add_job(
        run_weekly_job,
        trigger=CronTrigger(
            day_of_week="mon-fri",
            hour=9,
            minute=0,
            timezone="Asia/Karachi",
        ),
        id="weekly_leads_agent",
        name="Weekly Leads Scraping & Cold Emailing",
        misfire_grace_time=3600,  # Allow up to 1hr delay if server was down
    )

    logger.info("🗓️  Scheduler configured:")
    for job in scheduler.get_jobs():
        logger.info(f"   Job: {job.name} | Trigger: {job.trigger}")
    logger.info("Scheduler running. Press Ctrl+C to stop.")

    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        logger.info("Scheduler stopped.")


if __name__ == "__main__":
    main()
