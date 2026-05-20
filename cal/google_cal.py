import os
import traceback
from datetime import date, datetime, timedelta

import requests
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

from cal.local_cal import add_local_event
from config.settings import GOOGLE_CREDENTIALS_PATH, GOOGLE_TOKEN_PATH, USE_GOOGLE_CALENDAR
from tasks.task_manager import get_unsynced_tasks, mark_synced

SCOPES = ["https://www.googleapis.com/auth/calendar"]


def check_internet():
    try:
        requests.get("https://www.google.com", timeout=3)
        return True
    except Exception:
        return False


def get_service():
    try:
        if not USE_GOOGLE_CALENDAR:
            return None

        creds = None
        if os.path.exists(GOOGLE_TOKEN_PATH):
            creds = Credentials.from_authorized_user_file(GOOGLE_TOKEN_PATH, SCOPES)

        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
            else:
                if not os.path.exists(GOOGLE_CREDENTIALS_PATH):
                    print(f"⚠️ Google credentials not found at {GOOGLE_CREDENTIALS_PATH}")
                    return None
                flow = InstalledAppFlow.from_client_secrets_file(GOOGLE_CREDENTIALS_PATH, SCOPES)
                creds = flow.run_local_server(port=0)

            os.makedirs(os.path.dirname(GOOGLE_TOKEN_PATH), exist_ok=True)
            with open(GOOGLE_TOKEN_PATH, "w", encoding="utf-8") as token:
                token.write(creds.to_json())

        return build("calendar", "v3", credentials=creds)
    except Exception as e:
        print(f"❌ Google Calendar service error: {e}")
        traceback.print_exc()
        return None


def sync_pending_tasks():
    try:
        service = get_service()
        tasks = get_unsynced_tasks()
        if not service:
            for task in tasks:
                start = task["start_date"] or date.today().isoformat()
                end = task["deadline"] or start
                add_local_event(f"Mycroft: {task['title']}", start, end)
            return

        for task in tasks:
            try:
                start_date = task["start_date"] or date.today().isoformat()
                deadline = task["deadline"] or start_date
                start_day = datetime.fromisoformat(start_date).date()
                display_end_date = datetime.fromisoformat(deadline).date()
                if display_end_date < start_day:
                    display_end_date = start_day
                    deadline = start_date
                google_end_date = (display_end_date + timedelta(days=1)).isoformat()

                event = {
                    "summary": f"Mycroft: {task['title']}",
                    "description": task["description"] or "",
                    "start": {"date": start_date},
                    "end": {"date": google_end_date},
                }

                created = service.events().insert(calendarId="primary", body=event).execute()
                mark_synced(task["id"])
                print(
                    "✅ Synced task '{title}' from {start} to {end}: {link}".format(
                        title=task["title"],
                        start=start_date,
                        end=deadline,
                        link=created.get("htmlLink", ""),
                    )
                )
            except Exception as e:
                print(f"❌ Failed to sync task '{task['title']}': {e}")
                traceback.print_exc()
    except Exception as e:
        print(f"❌ sync_pending_tasks error: {e}")
        traceback.print_exc()


def try_sync():
    try:
        if not check_internet():
            print("⚠️ Offline, skipping Google Calendar sync.")
            return
        sync_pending_tasks()
    except Exception as e:
        print(f"❌ try_sync error: {e}")
        traceback.print_exc()


def delete_calendar_event(title):
    try:
        if not check_internet():
            print("⚠️ Offline, cannot delete Google Calendar event right now.")
            return

        service = get_service()
        if not service:
            return

        query = f"Mycroft: {title}"
        events = service.events().list(calendarId="primary", q=query, singleEvents=True).execute()
        items = events.get("items", [])
        if not items:
            print(f"ℹ️ No calendar events found for {query}")
            return

        for event in items:
            service.events().delete(calendarId="primary", eventId=event["id"]).execute()
            print(f"✅ Deleted calendar event: {event.get('summary', title)}")
    except Exception as e:
        print(f"❌ delete_calendar_event error: {e}")
        traceback.print_exc()


def rename_calendar_event(old_title, new_title):
    try:
        if not check_internet():
            print("⚠️ Offline, cannot rename Google Calendar event right now.")
            return

        service = get_service()
        if not service:
            return

        query = f"Mycroft: {old_title}"
        events = service.events().list(calendarId="primary", q=query, singleEvents=True).execute()
        items = events.get("items", [])
        if not items:
            print(f"ℹ️ No calendar events found for {query}")
            return

        for event in items:
            event["summary"] = f"Mycroft: {new_title}"
            service.events().update(calendarId="primary", eventId=event["id"], body=event).execute()
            print(f"✅ Renamed calendar event: {old_title} -> {new_title}")
    except Exception as e:
        print(f"❌ rename_calendar_event error: {e}")
        traceback.print_exc()
