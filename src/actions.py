"""Turn risk scores into huddle actions. Plain rules so a clinic manager can audit every suggestion."""
from __future__ import annotations

import pandas as pd

VIDEO_ELIGIBLE = {"chronic_followup", "acute"}  # visit types that can safely switch to video
DOUBLE_BOOK_EXPECTED = 1.5  # expected no-shows in one provider half-day that justify one overbook

ACTION_TEXT = {
    "double_book": "Double-book this slot",
    "offer_video": "Call: offer a video visit",
    "reminder_call": "Reminder call today",
    "text_reminder": "Send text reminder",
    "none": "No action",
}


def half_day(slot_time: str) -> str:
    return "AM" if slot_time < "12:00" else "PM"


def suggest_actions(day: pd.DataFrame) -> pd.Series:
    """day: one clinic-day of scheduled appointments with p_no_show, risk_tier, modality, visit_type,
    provider_id, slot_time. Returns an action code per row (same index)."""
    act = pd.Series("none", index=day.index, dtype=object)
    act[day.risk_tier == "medium"] = "text_reminder"
    high = day.risk_tier == "high"
    video_ok = (day.modality == "in_person") & day.visit_type.isin(VIDEO_ELIGIBLE)
    act[high & video_ok] = "offer_video"
    act[high & ~video_ok] = "reminder_call"
    # One overbook per provider half-day when the expected no-shows are high: put it on the riskiest slot.
    for _, g in day.groupby([day.provider_id, day.slot_time.map(half_day)]):
        if g.p_no_show.sum() >= DOUBLE_BOOK_EXPECTED:
            act[g.p_no_show.idxmax()] = "double_book"
    return act


def open_slot_suggestions(open_slots: pd.DataFrame) -> list[dict]:
    """Group open slots by provider and half-day with a fill suggestion."""
    out = []
    if open_slots.empty:
        return out
    os_ = open_slots.assign(half=open_slots.slot_time.map(half_day))
    for (pid, name, half), g in os_.groupby(["provider_id", "provider_name", "half"], sort=False):
        tip = ("Hold for same-day sick calls" if half == "AM"
               else "Offer to waitlist or book video follow-ups")
        out.append({"provider_id": pid, "provider": name, "half": half, "times": list(g.slot_time), "tip": tip})
    return sorted(out, key=lambda r: (r["half"], -len(r["times"]), r["times"][0]))
