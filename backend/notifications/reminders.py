"""
Reminders for anything waiting at the same step: after 7, 14 and 30 days, then every 30 days
until it moves on. An Admin can pause the reminders for one item (with a reason, and an optional
date to resume them); unfinished profiles and drafts pause by themselves after 90 days.

What is waiting, and for whom, is decided in medicines.waiting. This module keeps track of
each item (WaitingItem) and of every pause and resume (ReminderPauseLog). The daily
send_action_reminders command and the Waiting work page both use it.
"""
import datetime

from django.utils import timezone

from .models import ReminderPauseLog, WaitingItem

FIRST_REMINDERS = [7, 14, 30]
REPEAT_EVERY = 30
ESCALATE_AT = 30          # from 30 days, staff reminders are copied to the Admins
AUTO_PAUSE_AFTER = 90     # drafts and unfinished profiles stop after 90 days without a response
AUTO_PAUSE_STAGES = {'DRAFT', 'INCOMPLETE'}
AUTO_PAUSE_REASON = f'No response after {AUTO_PAUSE_AFTER} days'


def marks_until(days):
    """The reminder days reached after `days`: 7, 14, 30, 60, 90, ..."""
    marks = [d for d in FIRST_REMINDERS if d <= days]
    return marks + list(range(FIRST_REMINDERS[-1] + REPEAT_EVERY, days + 1, REPEAT_EVERY))


def next_mark(sent):
    last = max(sent, default=0)
    for mark in FIRST_REMINDERS:
        if mark > last:
            return mark
    return last + REPEAT_EVERY


def days_waiting(row, now=None):
    return max(((now or timezone.now()) - row.waiting_since).days, 0)


def next_reminder_on(row):
    if row.paused:
        return None
    return timezone.localtime(row.waiting_since + datetime.timedelta(days=next_mark(row.reminders_sent))).date()


def log(row, action, reason='', by=None):
    ReminderPauseLog.objects.create(item=row.item, task=row.task, action=action, reason=reason, by=by)


def _clear_pause(row):
    row.paused = row.auto_paused = False
    row.pause_reason = ''
    row.paused_by = row.paused_at = row.resume_on = None


def update(row, waiting, save=True, today=None):
    """Bring one tracked item up to date with what is waiting now."""
    if row is None:
        row = WaitingItem(item=waiting.item, stage=waiting.stage, waiting_since=waiting.since)
    elif row.stage != waiting.stage:
        if row.paused and save:
            log(row, 'ended', 'Moved to the next step')
        row.stage, row.waiting_since, row.reminders_sent, row.last_reminder_at = waiting.stage, waiting.since, [], None
        row.keep_reminding = False
        _clear_pause(row)
    row.task, row.who, row.link, row.for_applicant = waiting.task[:255], waiting.who[:160], waiting.link[:255], waiting.for_applicant
    if row.paused and row.resume_on and row.resume_on <= (today or timezone.localdate()):
        if save:
            log(row, 'resumed', f'Resume date {row.resume_on:%d %b %Y} reached')
        _clear_pause(row)
        row.keep_reminding = True
    if save:
        row.save()
    return row


def sync(save=True):
    """Track everything waiting now. Returns [(row, waiting)]. Items that moved on are forgotten."""
    from medicines.waiting import all_waiting
    tracked = {r.item: r for r in WaitingItem.objects.all()}
    today = timezone.localdate()
    result, seen = [], set()
    for waiting in all_waiting():
        if waiting.item in seen:
            continue
        seen.add(waiting.item)
        result.append((update(tracked.get(waiting.item), waiting, save, today), waiting))
    if save:
        for item, row in tracked.items():
            if item not in seen:
                if row.paused:
                    log(row, 'ended', 'Finished or no longer waiting')
                row.delete()
    return result


def track(obj, save=True):
    """The tracked row for one application or applicant account, or None if nothing waits."""
    from medicines.waiting import waiting_for
    waiting = waiting_for(obj)
    if waiting is None:
        return None
    return update(WaitingItem.objects.filter(item=waiting.item).first(), waiting, save)


def pause(row, reason, by=None, resume_on=None, auto=False):
    row.paused, row.auto_paused = True, auto
    row.pause_reason, row.paused_by, row.paused_at, row.resume_on = reason, by, timezone.now(), resume_on
    row.save()
    log(row, 'auto_paused' if auto else 'paused', reason + (f' (until {resume_on:%d %b %Y})' if resume_on else ''), by)


def resume(row, by=None):
    _clear_pause(row)
    row.keep_reminding = True
    row.save()
    log(row, 'resumed', 'Resumed by an Admin', by)


def should_auto_pause(row, now=None):
    """Drafts and unfinished profiles after 90 days, once the person has had a reminder and 30 days to respond."""
    now = now or timezone.now()
    if not (row.for_applicant and row.stage in AUTO_PAUSE_STAGES) or row.keep_reminding or row.paused:
        return False
    if days_waiting(row, now) < AUTO_PAUSE_AFTER or not row.reminders_sent:
        return False
    return row.last_reminder_at is None or now - row.last_reminder_at >= datetime.timedelta(days=REPEAT_EVERY)
