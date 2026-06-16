"""
Quilo Tablet Study Tool — brain.py
Push files:
  adb push brain.py  /sdcard/Quilo/brain.py
  adb push logo.png  /sdcard/Quilo/logo.png
Sync import:
  adb push quilo_data.json /sdcard/Quilo/quilo_import.json  then tap Sync > Import
Sync export:
  tap Sync > Export  then:  adb pull /sdcard/Quilo/quilo_export.json
"""

import json, os, uuid, random, re, time
from datetime import datetime, timedelta
from kivy.core.window import Window

from kivy.uix.screenmanager import ScreenManager, Screen, NoTransition
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.gridlayout import GridLayout
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.scrollview import ScrollView
from kivy.uix.label import Label
#from kivy.core.text import LabelBase
#LabelBase.register(name='Icons', fn_regular='material-icons.ttf')
from kivy.uix.button import Button
from kivy.uix.textinput import TextInput
from kivy.uix.popup import Popup
from kivy.uix.widget import Widget
from kivy.uix.image import Image
from kivy.uix.behaviors import ButtonBehavior
from kivy.graphics import Color, RoundedRectangle, Rectangle, Line
from kivy.clock import Clock
from kivy.metrics import dp, sp
from kivy.utils import get_color_from_hex
import hmac, hashlib
from kivy.config import Config
Config.set('graphics', 'max_fps', '30')

# ═══════════════════════════════════════════════════════════
# CONSTANTS & COLORS
# ═══════════════════════════════════════════════════════════
DAY_NAMES   = ["Monday","Tuesday","Wednesday","Thursday","Friday","Saturday","Sunday"]
DATA_FILE   = "/sdcard/Quilo/quilo_data.json"
EXPORT_FILE = "/sdcard/Quilo/quilo_export.json"
IMPORT_FILE = "/sdcard/Quilo/quilo_import.json"
SYNC_FLUSH_FLAG  = "/sdcard/Quilo/.sync_flush"
SYNC_FLUSH_ACK   = "/sdcard/Quilo/.sync_flush_ack"
SYNC_PUSH_FLAG   = "/sdcard/Quilo/.sync_push"
SYNC_PUSH_ACK    = "/sdcard/Quilo/.sync_push_ack"
LOGO_FILE   = "/sdcard/Quilo/logo.png"
BRAIN_LOG   = "/sdcard/Quilo/brain.log"
SR_FILE       = "/sdcard/Quilo/spaced_repetition.json"
SR_IMPORT_FILE= "/sdcard/Quilo/spaced_repetition_import.json"
BOX_INTERVALS = [1, 2, 4, 9, 14]
IDLE_TIMEOUT  = 60   # seconds of no touch → screensaver

QUILO_HMAC_SECRET = b"SENT1NEL_QUILO_HMAC_##V5_SECRET"  # identical copy

def _sign_quilo(data: dict) -> dict:
    payload = {k: v for k, v in data.items() if k != "_sig"}
    canonical = json.dumps(payload, sort_keys=True).encode()
    sig = hmac.new(QUILO_HMAC_SECRET, canonical, hashlib.sha256).hexdigest()
    return {**payload, "_sig": sig}

# ═══════════════════════════════════════════════════════════
# Library
# ═══════════════════════════════════════════════════════════

C = {
    'bg':       get_color_from_hex('#080f1eff'),
    'sidebar':  get_color_from_hex('#060c17ff'),
    'card':     get_color_from_hex('#111827ff'),
    'card2':    get_color_from_hex('#1e293bff'),
    'card3':    get_color_from_hex('#2d3f55ff'),
    'accent':   get_color_from_hex('#3b82f6ff'),
    'accent2':  get_color_from_hex('#1d4ed8ff'),
    'success':  get_color_from_hex('#10b981ff'),
    'success2': get_color_from_hex('#059669ff'),
    'warning':  get_color_from_hex('#f59e0bff'),
    'warning2': get_color_from_hex('#d97706ff'),
    'danger':   get_color_from_hex('#ef4444ff'),
    'danger2':  get_color_from_hex('#dc2626ff'),
    'purple':   get_color_from_hex('#8b5cf6ff'),
    'purple2':  get_color_from_hex('#7c3aedff'),
    'cyan':     get_color_from_hex('#06b6d4ff'),
    'green_bg': get_color_from_hex('#052e1cff'),
    'text':     get_color_from_hex('#f1f5f9ff'),
    'text2':    get_color_from_hex('#94a3b8ff'),
    'text3':    get_color_from_hex('#475569ff'),
    'transp':   (0, 0, 0, 0),
}

ICONS = {
    'anchor': '\uF035',      # ⚓
    'pencil': '\uF3EB',      # ✎
    'clock': '\uF150',       # ⏰
    'check_empty': '\uF131', # ☐
    'check_done': '\uF132',  # ☑
    'settings': '\uF1C6',    # ⚙️
    'trash': '\uF1F8',       # 🗑️
    'add': '\uF415',         # +
}

# ═══════════════════════════════════════════════════════════
# SHARED STATE
# ═══════════════════════════════════════════════════════════
state = {
    'routines':                     [],
    'routines_enabled':             {},
    'current_routine':              None,
    'routine_schedules':            {},
    'day_groups':                   {},
    'exams':                        [],
    'activity_sets':                {},
    'super_sets':                   {},
    'set_used_activities':          {},
    'current_streak':               0,
    'longest_streak':               0,
    'last_streak_date':             None,
    'weekly_goal_hours':            42,
    'today_study_time':             0,
    'last_reset_date':              None,
    'total_time_studied_this_week': 0,
    'sr_items':                     [],
    'exam_todos':                   {},
    'mini_todos':                   [],
    'daily_task_completions':       {},
    'sr_last_processed_date':       '',
    'screensaver_mode': 'normal',   # 'disabled' | 'normal'
    'study_activities': {},         # {routine: {day_or_group: [time_ranges]}}
    'last_weekly_reset':            '',
    'streak_freezes':               0,
    'last_reset_date':              '',
    'study_block_completions':      {},
    'tb_routines':                  {},  # Seeded as an empty dictionary
    'tb_today_override':            None,
}

_saved_ts: dict = {}
# ═══════════════════════════════════════════════════════════
# BACKGROUND TASK SUSPENSION SYSTEM
# ═══════════════════════════════════════════════════════════
_bg_registry  = {}   # name -> (func, interval)
_bg_events    = {}   # name -> ClockEvent | None

_cached_time_str = ["", 0] # [string, last_minute_updated]

def get_efficient_time():
    now = datetime.now()
    if now.minute != _cached_time_str[1]:
        _cached_time_str[0] = now.strftime('%I:%M %p').lstrip('0')
        _cached_time_str[1] = now.minute
    return _cached_time_str[0]

def bg_schedule(name, func, interval):
    """Register and start a suspendable background Clock event."""
    ev = Clock.schedule_interval(func, interval)
    _bg_registry[name] = (func, interval)
    _bg_events[name]   = ev
    return ev

def suspend_bg():
    """Cancel all registered background events (screensaver enter)."""
    for name, ev in _bg_events.items():
        if ev:
            try: ev.cancel()
            except: pass
    _bg_events.clear()

def resume_bg():
    """Restart all registered background events (screensaver leave)."""
    for name, (func, interval) in _bg_registry.items():
        _bg_events[name] = Clock.schedule_interval(func, interval)

pomo_state = {
    'running':     False,
    'paused':      False,
    'is_work':     True,
    'remaining':   25 * 60,
    'total':       25 * 60,
    'timer_type':          '25/5',
    'custom_work_secs':    25 * 60,
    'custom_break_secs':    5 * 60,
    # Alert: flashing red screensaver when a pomo phase ends
    'alert':               False,
    'alert_phase':         '',   # e.g. 'Work Complete!' or 'Break Over!'
}

makeup_state = {
    'active':         False,
    'block':          None,   # points to a completion-record dict
    'remaining_secs': 0,
    'total_secs':     0,
    'running':        False,
    'paused':         True,
    'completed':      False,
    '_saved_secs':    0,      # already committed to today_study_time
}
_mu_clock_ev = [None]

study_state = {
    'running': False,
    'paused':  False,
    'elapsed': 0,      # accumulated seconds this session
    '_wall':   0.0,    # wall-clock time of last start/resume
}

sm_ref      = None
sidebar_ref = None

def _on_screen_change(sm_instance, new_screen_name):
    global sidebar_ref
    if sidebar_ref is None:
        return
    if new_screen_name == 'screensaver':
        sidebar_ref.size_hint_x = None
        sidebar_ref.width   = 0
        sidebar_ref.opacity = 0
    else:
        collapsed = getattr(sidebar_ref, '_collapsed', False)
        sidebar_ref.size_hint_x = None
        sidebar_ref.width   = 0 if collapsed else dp(195)
        sidebar_ref.opacity = 0 if collapsed else 1
        if sidebar_ref.parent:
            sidebar_ref.parent.do_layout()
        resume_bg()
        save_data(["study"])
        _sr_process_missed()
        if hasattr(sidebar_ref, '_tick'):
            sidebar_ref._tick(0)
        if sm_ref and sm_ref.has_screen('home'):
            h = sm_ref.get_screen('home')
            if hasattr(h, '_update_stats'): h._update_stats(0)
    # Avoid explicit garbage collection here to reduce UI stutters on older tablets.
    # Let Python's GC run automatically unless memory pressure becomes observable.
    # gc.collect()

_IMPORT_KEYS = ['routines', 'current_routine', 'routine_schedules',
                'day_groups', 'exams', 'activity_sets', 'super_sets',
                'set_used_activities', 'current_streak', 'longest_streak',
                'last_streak_date', 'weekly_goal_hours', 'today_study_time',
                'last_reset_date', 'total_time_studied_this_week',
                'routines_enabled', 'screensaver_mode',
                'last_weekly_reset', 'streak_freezes', 'exam_todos', 'mini_todos',
                'daily_task_completions', 'sr_items', 'sr_last_processed_date',
                'study_activities', 'study_block_completions',
                'tb_routines', 'tb_today_override', 'block_study_categories']

# ═══════════════════════════════════════════════════════════
# DATA
# ═══════════════════════════════════════════════════════════
def _brain_log(msg: str) -> None:
    """Append to brain.log on tablet (best-effort) and print."""
    line = f"{datetime.now().isoformat()}  {msg}"
    print(line)
    try:
        os.makedirs("/sdcard/Quilo", exist_ok=True)
        with open(BRAIN_LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def ensure_data_file() -> bool:
    """
    Create quilo_data.json if missing or empty.
    Returns True when the file exists with content after this call.
    """
    try:
        if os.path.exists(DATA_FILE) and os.path.getsize(DATA_FILE) > 0:
            return True
        _brain_log(f"ensure_data_file: missing or empty — creating {DATA_FILE}")
        today_s = datetime.now().strftime("%Y-%m-%d")
        if not state.get("last_reset_date"):
            state["last_reset_date"] = today_s
        now_ts = datetime.now().isoformat()
        global _saved_ts
        for group in ("study", "structure", "todos", "settings", "sr"):
            _saved_ts.setdefault(group, now_ts)
        ok = save_data(["study", "structure", "todos", "settings", "sr"])
        exists = os.path.exists(DATA_FILE) and os.path.getsize(DATA_FILE) > 0
        _brain_log(f"ensure_data_file: save_ok={ok} exists={exists} size="
                   f"{os.path.getsize(DATA_FILE) if exists else 0}")
        return exists
    except Exception as e:
        _brain_log(f"ensure_data_file FAILED: {e}")
        return False


def load_data():
    if not os.path.exists(DATA_FILE):
        auto_import_check()
    else:
        try:
            with open(DATA_FILE, 'r') as f:
                d = json.load(f)
            for k in _IMPORT_KEYS:
                if k in d:
                    state[k] = d[k]
            global _saved_ts
            _saved_ts = dict(d.get('_ts', {}))
        except Exception as e:
            _brain_log(f"Load error: {e}")
        auto_import_check()

    state.setdefault('tb_routines', {})
    state.setdefault('tb_today_override', None)
    state.setdefault('mini_todos', [])
    state.setdefault('daily_task_completions', {})
    state.setdefault('sr_items', [])
    state.setdefault('streak_freezes', 0)
    # One-time migration from legacy spaced_repetition.json
    if not state.get('sr_items') and os.path.exists(SR_FILE):
        leg = _load_sr_file()
        if leg.get('items'):
            state['sr_items'] = leg['items']
            if leg.get('last_processed_date'):
                state['sr_last_processed_date'] = leg['last_processed_date']
            save_data(['sr'])
            _brain_log("Migrated spaced_repetition.json → quilo_data.json")
    _sr_process_missed()
    _auto_import_sr()
    ensure_data_file()

def _write_json_atomic(path: str, data_dict: dict) -> None:
    """Write JSON atomically preserving inode (required for ADB FUSE cache)."""
    tmp_path = path + ".tmp"
    with open(tmp_path, "w", encoding='utf-8') as f:
        json.dump(data_dict, f, separators=(",", ":"))
        f.flush()
        os.fsync(f.fileno())
    with open(path, "w", encoding='utf-8') as f_out:
        with open(tmp_path, "r", encoding='utf-8') as f_in:
            f_out.write(f_in.read())
        f_out.flush()
        os.fsync(f_out.fileno())
    os.remove(tmp_path)

# ── NEW save_data in brain.py ────────────────────────────────────────────────
def save_data(touched_groups=None):
    """
    touched_groups: list of group names whose data actually changed this call.
    Returns True if quilo_data.json was written successfully.
    """
    global _saved_ts
    # Fix: Safely handle default parameter without breaking empty lists
    if touched_groups is None:
        touched_groups = ["study"]

    try:
        os.makedirs("/sdcard/Quilo", exist_ok=True)
        today_s = datetime.now().strftime('%Y-%m-%d')
        
        # Fix: Check the list directly
        study_touched = 'study' in touched_groups
        if study_touched or state.get('today_study_time', 0) > 0:
            state['last_reset_date'] = today_s
            
        d = {k: state.get(k) for k in _IMPORT_KEYS}
        d['last_modified'] = datetime.now().isoformat()

        now_ts = datetime.now().isoformat()
        existing_ts = dict(_saved_ts)
        if not existing_ts and os.path.exists(DATA_FILE):
            try:
                with open(DATA_FILE, 'r', encoding='utf-8') as f:
                    existing_ts = json.load(f).get('_ts', {})
            except Exception:
                existing_ts = {}

        d["_ts"] = dict(existing_ts)

        # Bump timestamps ONLY for groups that changed
        for group in touched_groups:
            d["_ts"][group] = now_ts

        signed = _sign_quilo(d)
        _write_json_atomic(DATA_FILE, signed)
        _saved_ts = dict(d["_ts"])
        if not os.path.exists(DATA_FILE):
            _brain_log(f"Save error: file missing after write {DATA_FILE}")
            return False
        _brain_log(f"Saved groups={touched_groups} today={d.get('today_study_time')}min")
        return True
    except Exception as e:
        _brain_log(f"Save error: {e}")
        try:
            if os.path.exists(DATA_FILE + ".tmp"):
                os.remove(DATA_FILE + ".tmp")
        except Exception:
            pass
        return False

def check_weekly_reset():
    today = datetime.now().date()
    # Find the most recent Sunday (could be today if today is Sunday)
    days_since_sunday = (today.weekday() + 1) % 7
    last_sunday = today - timedelta(days=days_since_sunday)
    last_sunday_str = last_sunday.strftime('%Y-%m-%d')
    last_reset = state.get('last_weekly_reset') or ''
    if last_reset >= last_sunday_str:
        return
    state['total_time_studied_this_week'] = 0
    state['last_weekly_reset']            = last_sunday_str
    state['streak_freezes']               = 1
    save_data(["study"])
    print(f"[Quilo] Weekly study total reset for week of {last_sunday_str}")

def check_daily_reset():
    today_str = datetime.now().date().strftime('%Y-%m-%d')
    if state.get('last_reset_date') == today_str:
        return
    state['today_study_time'] = 0
    state['last_reset_date'] = today_str
    # Reset daily recurring todos so they re-appear every day
    try:
        changed = False
        for t in state.setdefault('mini_todos', []):
            if t.get('recurrence') == 'daily' and t.get('completed', False):
                t['completed'] = False
                changed = True
        if changed:
            save_data(['todos'])
    except Exception:
        pass
    save_data(["study"])
    print(f"[Quilo] Daily study time reset for {today_str}")


def check_streak_status():
    """Use a streak freeze if the user missed a day, otherwise break the streak."""
    check_weekly_reset()  # Ensure Sunday's freeze is granted before checking
    
    current_streak = int(state.get('current_streak', 0) or 0)
    last_streak = state.get('last_streak_date')
    if current_streak == 0 or not last_streak:
        return
    try:
        last_date = datetime.strptime(last_streak, '%Y-%m-%d').date()
    except Exception:
        return
    today = datetime.now().date()
    diff = (today - last_date).days
    if diff <= 1:
        return
        
    missed_days = diff - 1
    freezes = int(state.get('streak_freezes', 0) or 0)
    
    if freezes >= missed_days:
        state['streak_freezes'] = freezes - missed_days
        state['last_streak_date'] = (today - timedelta(days=1)).strftime('%Y-%m-%d')
        save_data(["study"])
        _brain_log(f"Streak freeze used; streak preserved at {state.get('current_streak')} days")
    else:
        state['current_streak'] = 0
        state['streak_freezes'] = 0  # Clear any insufficient freezes
        save_data(["study"])
        _brain_log("Streak broken due to missed day and no freezes remaining")


def _add_study_time(seconds):
    if seconds <= 0:
        return
    
    # Execute background rollovers before applying new study time
    check_weekly_reset()
    check_daily_reset()
    check_streak_status()
    
    mins = round(seconds / 60)
    state['today_study_time']             = state.get('today_study_time', 0) + mins
    state['total_time_studied_this_week'] = state.get('total_time_studied_this_week', 0) + mins
    today_s = datetime.now().strftime('%Y-%m-%d')
    state['last_reset_date'] = today_s
    if state.get('today_study_time', 0) >= 25:
        last_s = state.get('last_streak_date')
        if last_s != today_s:  # only fire once per calendar day
            yest_s = (datetime.now().date() - timedelta(days=1)).strftime('%Y-%m-%d')
            if last_s == yest_s:
                state['current_streak'] = state.get('current_streak', 0) + 1
            else:
                state['current_streak'] = 1
            state['last_streak_date'] = today_s
            state['longest_streak'] = max(
                state.get('longest_streak', 0),
                state.get('current_streak', 0))
    _distribute_study_time_to_blocks()
    save_data()

def study_pause_toggle():
    if not study_state['running']:
        return
    if study_state['paused']:
        study_state['paused'] = False
        study_state['_wall']  = time.time()
    else:
        study_state['elapsed'] += int(time.time() - study_state['_wall'])
        study_state['paused']   = True

def study_stop_and_save():
    if not study_state['running']:
        return 0
    if not study_state['paused']:
        study_state['elapsed'] += int(time.time() - study_state['_wall'])
    elapsed = study_state['elapsed']
    study_state.update(running=False, paused=False, elapsed=0, _wall=0.0)
    if elapsed > 0:
        _add_study_time(elapsed)
        save_data(["study"])  # ensure flush even if _add_study_time path skipped
    return elapsed

def import_from_file(path):
    if not os.path.exists(path):
        return False, f"File not found:\n{path}"
    try:
        with open(path, 'r') as f:
            d = json.load(f)
        if not isinstance(d, dict):
            return False, "Invalid file format."

        imp_ts = d.get("_ts", {})

        # Use in-memory _saved_ts (NOT disk) to avoid data loss from unflushed changes
        existing_ts = dict(_saved_ts)

        _GROUPS = {
            "study":     ["today_study_time", "total_time_studied_this_week",
                          "current_streak", "longest_streak", "last_streak_date",
                          "last_reset_date", "last_weekly_reset", "streak_freezes", "study_block_completions"],
            "structure": ["routines", "routines_enabled", "routine_schedules",
                          "day_groups", "exams", "activity_sets", "super_sets",
                          "study_activities", "set_used_activities"],
            "todos":     ["exam_todos", "mini_todos", "daily_task_completions"],
            "sr":        ["sr_items", "sr_last_processed_date"],
            "settings":  ["weekly_goal_hours", "screensaver_mode"],
        }

        imported = 0
        local_study_mins = state.get('today_study_time', 0)
        local_study_rd   = state.get('last_reset_date')
        local_week_mins  = state.get('total_time_studied_this_week', 0)

        for group, keys in _GROUPS.items():
            imp_g = imp_ts.get(group, "1970-01-01T00:00:00")
            cur_g = existing_ts.get(group, "1970-01-01T00:00:00")
            if imp_g > cur_g:           # import is strictly newer → take it
                for k in keys:
                    if k in d:
                        state[k] = d[k]; imported += 1
            # else: local data is newer or identical for this group — keep it

        # Study minutes: never let a newer import with stale reset data
        imp_study_mins = int(d.get('today_study_time', 0) or 0)
        imp_study_rd   = d.get('last_reset_date')
        imp_week_mins  = d.get('total_time_studied_this_week', 0)
        local_study_mins = int(local_study_mins or 0)
        today_s = datetime.now().strftime('%Y-%m-%d')
        l_rd = (local_study_rd or '') if local_study_rd is not None else ''
        i_rd = (imp_study_rd or '') if imp_study_rd is not None else ''

        if i_rd == today_s and l_rd == today_s:
            state['today_study_time'] = max(local_study_mins, imp_study_mins)
            state['last_reset_date'] = today_s
        elif i_rd == today_s:
            state['today_study_time'] = imp_study_mins
            state['last_reset_date'] = today_s
        elif l_rd == today_s:
            state['today_study_time'] = local_study_mins
            state['last_reset_date'] = l_rd
        elif l_rd and l_rd == i_rd:
            state['today_study_time'] = max(local_study_mins, imp_study_mins)
            state['last_reset_date'] = l_rd
        elif l_rd and i_rd:
            if l_rd > i_rd:
                state['today_study_time'] = local_study_mins
                state['last_reset_date'] = l_rd
            else:
                state['today_study_time'] = imp_study_mins
                state['last_reset_date'] = i_rd
        else:
            state['today_study_time'] = max(local_study_mins, imp_study_mins)
            state['last_reset_date'] = l_rd or i_rd or today_s

        state['total_time_studied_this_week'] = max(
            int(local_week_mins or 0), int(imp_week_mins or 0),
            int(state.get('total_time_studied_this_week') or 0))
        state['streak_freezes'] = int(max(
            int(state.get('streak_freezes', 0) or 0),
            int(d.get('streak_freezes', 0) or 0)))

        # Streak: prefer the most recent streak date, but preserve the longer streak
        local_streak_date = state.get('last_streak_date') or ''
        imported_streak_date = (d.get('last_streak_date') or '')
        local_longest = int(state.get('longest_streak', 0) or 0)
        imported_longest = int(d.get('longest_streak', 0) or 0)
        if imported_streak_date > local_streak_date:
            state['current_streak'] = int(d.get('current_streak', 0) or 0)
            state['last_streak_date'] = imported_streak_date
        else:
            state['current_streak'] = int(state.get('current_streak', 0) or 0)
        state['longest_streak'] = max(local_longest, imported_longest, state.get('current_streak', 0))

        if imported == 0:
            return False, "No newer Quilo data found in import file."

        # Merge timestamps: per group take MAX so neither side regresses
        merged_ts = {
            g: max(existing_ts.get(g, "1970-01-01T00:00:00"),
                   imp_ts.get(g,      "1970-01-01T00:00:00"))
            for g in _GROUPS
        }
        _save_with_ts(merged_ts)
        return True, (f"Imported {imported} data fields.\n\n"
                      "All screens have been refreshed.")
    except Exception as e:
        return False, f"Import failed:\n{str(e)}"


def _save_with_ts(ts_override: dict):
    """Save state to disk with a specific _ts dict (used after merging imports)."""
    try:
        os.makedirs("/sdcard/Quilo", exist_ok=True)
        d = {k: state.get(k) for k in _IMPORT_KEYS}
        d['last_modified'] = datetime.now().isoformat()
        d['_ts'] = ts_override
        _write_json_atomic(DATA_FILE, _sign_quilo(d))
        global _saved_ts
        _saved_ts = dict(ts_override)    
    except Exception as e:
        print(f"[Quilo] _save_with_ts error: {e}")

def export_to_file(path):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        
        # 1. Build the base data package from state keys
        d = {k: state[k] for k in _IMPORT_KEYS}
        
        # 2. Inject critical sync metadata required by the import engine
        d['last_modified'] = datetime.now().isoformat()
        d['_ts'] = dict(_saved_ts)
        
        # 3. Sign the export payload to ensure cryptographic compatibility
        signed_d = _sign_quilo(d)
        
        with open(path, 'w') as f:
            json.dump(signed_d, f, indent=2)
            
        return True, (f"Saved to:\n{path}\n\n"
                      f"On your PC run:\n  adb pull {path}")
    except Exception as e:
        return False, f"Export failed:\n{str(e)}"

def auto_import_check():
    if not os.path.exists(IMPORT_FILE):
        return
    try:
        cur_ts = ''
        if os.path.exists(DATA_FILE):
            with open(DATA_FILE, 'r') as f:
                cur_ts = json.load(f).get('last_modified', '')
        with open(IMPORT_FILE, 'r') as f:
            imp = json.load(f)
        if imp.get('last_modified', '') > cur_ts:
            ok, msg = import_from_file(IMPORT_FILE)
            if ok:
                print(f"[Quilo] Auto-imported newer data from laptop")
    except Exception as e:
        print(f"[Quilo] Auto-import check error: {e}")

def _check_sync_pull(dt):
    try:
        if not os.path.exists(SYNC_FLUSH_FLAG):
            return
        ok = save_data([])
        try:
            os.remove(SYNC_FLUSH_FLAG)
        except Exception:
            pass
        try:
            open(SYNC_FLUSH_ACK, "w").close()
        except Exception:
            pass
        if ok:
            _brain_log("sync_pull: flushed, ack sent")
    except Exception as e:
        _brain_log(f"sync_pull error: {e}") 

def _check_sync_push(dt):
    try:
        if not os.path.exists(SYNC_PUSH_FLAG):
            return
        if not os.path.exists(IMPORT_FILE):
            return  # Flag present but import not yet transferred — wait for next tick
        # Verify the file is fully transferred and readable
        try:
            with open(IMPORT_FILE, 'r') as f:
                json.load(f)
        except Exception:
            return
        ok, _ = import_from_file(IMPORT_FILE)
        if ok:
            _auto_import_sr()
            if sm_ref:
                for n in ['today', 'home', 'exams', 'spaced_rep', 'activity_sets']:
                    if sm_ref.has_screen(n) and sm_ref.current == n:
                        s = sm_ref.get_screen(n)
                        if hasattr(s, 'on_enter_refresh'):
                            s.on_enter_refresh()
        # Clean up regardless so laptop knows we processed it
        try:
            os.remove(IMPORT_FILE)
        except Exception:
            pass
        try:
            os.remove(SYNC_PUSH_FLAG)
        except Exception:
            pass
        try:
            open(SYNC_PUSH_ACK, "w").close()
        except Exception:
            pass
        _brain_log(f"sync_push: imported={ok}, ack sent")
    except Exception:
        pass

# ── SR file helpers ──────────────────────────────────────────────────────────
def _load_sr_file():
    if not os.path.exists(SR_FILE):
        return {'items': [], 'last_modified': ''}
    try:
        with open(SR_FILE, 'r') as f:
            d = json.load(f)
        if isinstance(d, list):
            return {'items': d, 'last_modified': ''}
        return d
    except:
        return {'items': [], 'last_modified': ''}

def _save_sr_file(items, last_processed_date=None):
    """Persist SR items into quilo_data.json (legacy helper name)."""
    state['sr_items'] = items
    if last_processed_date is not None:
        state['sr_last_processed_date'] = last_processed_date
    save_data(['sr'])


def _auto_import_sr():
    """Legacy: merge spaced_repetition_import.json into quilo_data if present."""
    if not os.path.exists(SR_IMPORT_FILE):
        return
    try:
        with open(SR_IMPORT_FILE, 'r') as f:
            imp = json.load(f)
        items = imp.get('items', imp if isinstance(imp, list) else [])
        if not items:
            return
        by_id = {i['id']: i for i in state.get('sr_items', []) if i.get('id')}
        for item in items:
            if item.get('id'):
                by_id[item['id']] = item
        state['sr_items'] = list(by_id.values())
        save_data(['sr'])
        print("[Quilo] Merged legacy SR import into quilo_data.json")
    except Exception as e:
        print(f"[Quilo] SR import error: {e}")


def _sr_process_missed():
    today     = datetime.now().date()
    today_str = today.strftime('%Y-%m-%d')
    if state.get('sr_last_processed_date') == today_str:
        return
    changed   = False
    for item in state['sr_items']:
        nr = item.get('next_review')
        if not nr:
            continue
        try:
            due = datetime.strptime(nr, '%Y-%m-%d').date()
        except:
            continue
        if due < today:
            item['box']         = max(1, item['box'] - 1)
            item['next_review'] = today_str
            changed = True
    if changed or state.get('sr_last_processed_date') != today_str:
        state['sr_last_processed_date'] = today_str
        _save_sr_file(state['sr_items'], today_str)

_sr_auto_shown    = [False]
_sr_pending_nudge = [False]

def _auto_show_sr_review(dt):
    global sm_ref
    if _sr_auto_shown[0]:
        return
    _sr_auto_shown[0] = True
    due = sr_get_due_items()
    if not due:
        return
    if sm_ref is None or sm_ref.current == 'screensaver':
        _sr_pending_nudge[0] = True
        return
    Clock.schedule_once(lambda dt2: _show_sr_nudge_if_due(), 0.4)


def _show_sr_nudge_if_due():
    global sm_ref
    if sm_ref is None or sm_ref.current == 'screensaver':
        return
    due = sr_get_due_items()
    if not due:
        return
    s  = sm_ref.get_screen('spaced_rep')
    pn = [None]
    body = BoxLayout(orientation='vertical', spacing=dp(12), padding=dp(20))
    _apply_bg(body, C['card'])
    body.add_widget(QLabel(
        text='Spaced Repetition Review Due',
        size=15, bold=True, color=C['warning'],
        halign='center', size_hint_y=None, height=dp(30)))
    body.add_widget(QLabel(
        text=f'{len(due)} item(s) ready for review today.',
        size=12, color=C['text2'],
        halign='center', size_hint_y=None, height=dp(26)))
    row = BoxLayout(spacing=dp(10), size_hint_y=None, height=dp(50))
    later_btn  = QBtn(text='Later',       bg=C['card3'],   size=13)
    review_btn = QBtn(text='Review Now',  bg=C['warning'], size=13)
    def _go(*_):
        pn[0].dismiss()
        sm_ref.current = 'spaced_rep'
        if hasattr(s, 'on_enter_refresh'):
            s.on_enter_refresh()
        Clock.schedule_once(lambda dt2: s._start_review(sr_get_due_items()), 0.5)
    later_btn.bind(on_press=lambda *_: pn[0].dismiss())
    review_btn.bind(on_press=_go)
    row.add_widget(later_btn); row.add_widget(review_btn)
    body.add_widget(row)
    pn[0] = make_popup('Review Reminder', body, (0.72, 0.44))
    pn[0].open()

# ── SR CRUD ──────────────────────────────────────────────────────────────────
def sr_get_due_items():
    today_str = datetime.now().date().strftime('%Y-%m-%d')
    due = [i for i in state['sr_items'] if i.get('next_review','9999') <= today_str]
    due.sort(key=lambda x: x['box'])
    return due

def sr_add_item(subject, topic):
    today_str = datetime.now().date().strftime('%Y-%m-%d')
    state['sr_items'].append({
        'id':           str(uuid.uuid4())[:8],
        'subject':      subject.strip(),
        'topic':        topic.strip(),
        'box':          1,
        'last_reviewed':None,
        'next_review':  today_str,
        'added_date':   today_str,
    })
    _save_sr_file(state['sr_items'])

def sr_review_item(item_id, success):
    today     = datetime.now().date()
    today_str = today.strftime('%Y-%m-%d')
    for item in state['sr_items']:
        if item['id'] == item_id:
            item['box']          = min(5, item['box']+1) if success else max(1, item['box']-1)
            item['last_reviewed']= today_str
            item['next_review']  = (today + timedelta(days=BOX_INTERVALS[item['box']-1])).strftime('%Y-%m-%d')
            break
    _save_sr_file(state['sr_items'])

def sr_delete_item(item_id):
    state['sr_items'] = [i for i in state['sr_items'] if i['id'] != item_id]
    _save_sr_file(state['sr_items'])

# ═══════════════════════════════════════════════════════════
# UTILITY
# ═══════════════════════════════════════════════════════════
def parse_time_range(time_str):
    try:
        parts = re.split(r'[-\u2013\u2014]', time_str.strip())
        if len(parts) != 2:
            return None, None
        def pt(s):
            s = s.strip().lower()
            pm = 'pm' in s; am = 'am' in s
            s = s.replace('am','').replace('pm','').strip()
            h, m = (map(int, s.split(':'))) if ':' in s else (int(s), 0)
            if pm and h != 12: h += 12
            elif am and h == 12: h = 0
            return datetime.now().replace(hour=h, minute=m, second=0, microsecond=0)
        return pt(parts[0]), pt(parts[1])
    except:
        return None, None

def is_current_time(time_str):
    s, e = parse_time_range(time_str)
    if not s or not e: return False
    now = datetime.now().replace(second=0, microsecond=0)
    return s <= now < e

def today_name():
    return DAY_NAMES[datetime.today().weekday()]

def get_today_activities():
    t = today_name()
    result = []
    for routine in state['routines']:
        enabled_map = state.get('routines_enabled', {})
        if not enabled_map.get(routine, True):
            continue
        sched = state['routine_schedules'].get(routine, {})
        if t in sched:
            for a in sched[t]:
                result.append((routine, t, a))
        for gname, days in state['day_groups'].get(routine, []):
            if t in days and gname in sched:
                for a in sched[gname]:
                    result.append((routine, gname, a))
    result.sort(key=lambda x: parse_time_range(x[2].get('time',''))[0] or datetime.max)
    return result

def get_current_activity():
    for _, _, act in get_today_activities():
        if is_current_time(act.get('time', '')):
            return act
    return None

def get_active_tb_routine():
    # Defensively fetch the dict, falling back to an empty one if None or missing
    routines = state.get('tb_routines')
    if not isinstance(routines, dict):
        routines = {}
        
    override = state.get('tb_today_override')
    if override and override in routines:
        return override, routines[override]
        
    for r_name, r_data in routines.items():
        if isinstance(r_data, dict) and r_data.get('is_daily'):
            return r_name, r_data
            
    return None, None

def get_current_tb_block():
    """Returns the currently active time block dict, if any."""
    r_name, r_data = get_active_tb_routine()
    if not r_data: return None
    now = datetime.now()
    for b in r_data.get('blocks', []):
        parsed = parse_24h_range(b.get('range', ''))
        if parsed:
            s, e, dur = parsed
            if s <= now < e:
                return b
    return None

def get_upcoming_exams(limit=5):
    today = datetime.now().date()
    result = []
    for e in state['exams']:
        try:
            d  = datetime.strptime(e['date'], '%Y-%m-%d').date()
            du = (d - today).days
            if du >= 0:
                result.append((du, e))
        except:
            pass
    result.sort(key=lambda x: x[0])
    return result[:limit]

def _ensure_one_routine_enabled(just_disabled: str) -> None:
    """
    Called after toggling a routine OFF.
    If that was the last enabled routine, randomly enables another one.
    """
    enabled_map = state.setdefault('routines_enabled', {})
    still_on = [r for r in state['routines']
                if r != just_disabled and enabled_map.get(r, True)]
    if not still_on and len(state['routines']) > 1:
        others = [r for r in state['routines'] if r != just_disabled]
        chosen = random.choice(others)
        enabled_map[chosen] = True
        print(f"[Routine] Auto-enabled '{chosen}' — last enabled routine was turned off")

def exam_urgency_color(days_until):
    if days_until <= 0: return C['danger']
    if days_until <= 2: return C['danger']
    if days_until <= 5: return C['warning']
    if days_until <= 10: return C['cyan']
    return C['success']

def resolve_activity_name(act_entry):
    name = act_entry.get('activity', '')
    if name in state['activity_sets']:
        if not act_entry.get('_resolved'):
            act_entry['_resolved'] = get_next_from_set(name)
        return f"{act_entry['_resolved']}  [{name}]"
    if name in state['super_sets']:
        return f"[SS] {name}"
    return name

def get_next_from_set(set_name):
    acts = state['activity_sets'].get(set_name, {}).get('activities', [])
    if not acts: return set_name
    used = state['set_used_activities'].get(set_name, [])
    available = [a for a in acts if a not in used]
    if not available:
        state['set_used_activities'][set_name] = []
        available = acts[:]
    chosen = random.choice(available)
    state['set_used_activities'].setdefault(set_name, []).append(chosen)
    return chosen

# ═══════════════════════════════════════════════════════════
# STYLED BASE WIDGETS
# ═══════════════════════════════════════════════════════════
def _apply_bg(widget, color, radius=0):
    def _draw(w, *_):
        # Only clear and redraw if the size is actually valid
        if w.width <= 0 or w.height <= 0:
            return
            
        w.canvas.before.clear()
        with w.canvas.before:
            Color(*color)
            if radius:
                RoundedRectangle(pos=w.pos, size=w.size, radius=[dp(radius)])
            else:
                Rectangle(pos=w.pos, size=w.size)
                
    # Optimization: Use 'size' only. Most widgets don't change 'pos' 
    # without also triggering a layout resize.
    widget.bind(size=_draw) 
    _draw(widget)

class Sp(Widget):
    pass

class QLabel(Label):
    def __init__(self, text='', size=13, color=None, bold=False,
                 halign='left', valign='middle', wrap=True, **kw):
        super().__init__(text=text, **kw)
        self.color     = color or C['text']
        self.font_size = sp(size)
        self.bold      = bold
        self.halign    = halign
        self.valign    = valign
        if wrap:
            self.bind(width=lambda w, v: setattr(w, 'text_size', (v, None)))

class QBtn(Button):
    def __init__(self, text='', bg=None, tc=None, size=13, bold=True,
                 h=dp(46), radius=10, **kw):
        super().__init__(text=text, **kw)
        self.bg_color           = list(bg or C['accent'])
        self.color              = tc or C['text']
        self.font_size          = sp(size)
        self.bold               = bold
        self.background_normal  = ''
        self.background_color   = C['transp']
        self.border             = (0, 0, 0, 0)
        self.size_hint_y        = None
        self.height             = h
        self._r                 = radius
        self._draw_bg()
        self.bind(pos=lambda *_: self._draw_bg(), size=lambda *_: self._draw_bg())

    def _draw_bg(self):
        self.canvas.before.clear()
        with self.canvas.before:
            Color(*self.bg_color)
            RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(self._r)])

    def set_color(self, color):
        self.bg_color = list(color)
        self._draw_bg()

class Card(BoxLayout):
    def __init__(self, color=None, radius=12, pad=dp(14), **kw):
        super().__init__(padding=pad, **kw)
        self._color  = color or C['card']
        self._radius = radius
        def _draw(w, *_):
            w.canvas.before.clear()
            with w.canvas.before:
                Color(*w._color)
                RoundedRectangle(pos=w.pos, size=w.size, radius=[dp(w._radius)])
        self.bind(pos=_draw, size=_draw)
        _draw(self)

class Divider(Widget):
    def __init__(self, **kw):
        super().__init__(size_hint_y=None, height=dp(1), **kw)
        def _draw(w, *_):
            w.canvas.before.clear()
            with w.canvas.before:
                Color(*C['card3'])
                Rectangle(pos=w.pos, size=w.size)
        self.bind(pos=_draw, size=_draw)
        _draw(self)

class QBar(Widget):
    def __init__(self, value=0.0, color=None, **kw):
        super().__init__(size_hint_y=None, height=dp(10), **kw)
        self._value = value
        self._color = color or C['cyan']
        self.bind(pos=self._draw, size=self._draw)
    def set_value(self, v):
        self._value = max(0.0, min(1.0, v))
        self._draw()
    def _draw(self, *_):
        self.canvas.clear()
        with self.canvas:
            Color(*C['card3'])
            RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(5)])
            Color(*self._color)
            fw = self.width * self._value
            if fw > dp(5):
                RoundedRectangle(pos=self.pos, size=(fw, self.height), radius=[dp(5)])

class DailyProgressWidget(FloatLayout):
    """Circular daily study progress for the Home screen Today card."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self._studied = 0
        self._goal    = 60
        self._done    = False

        self._val_lbl = QLabel(
            text='0m', size=15, bold=True, color=C['cyan'],
            halign='center', valign='middle',
            size_hint=(None, None), width=dp(84), height=dp(22),
            pos_hint={'center_x': 0.5, 'center_y': 0.52})
        self._sub_lbl = QLabel(
            text='', size=8, color=C['text2'],
            halign='center', valign='middle',
            size_hint=(None, None), width=dp(84), height=dp(15),
            pos_hint={'center_x': 0.5, 'center_y': 0.36})
        self.add_widget(self._val_lbl)
        self.add_widget(self._sub_lbl)
        self.bind(pos=self._draw, size=self._draw)

    def update(self, studied_mins, goal_mins):
        self._studied = int(studied_mins)
        self._goal    = max(1, int(goal_mins))
        self._done    = self._studied >= self._goal
        self._draw()
        self._refresh_labels()

    def _refresh_labels(self):
        h_, m_ = divmod(self._studied, 60)
        self._val_lbl.text  = f'{h_}h {m_}m' if h_ else f'{m_}m'
        self._val_lbl.color = C['success'] if self._done else C['cyan']
        if self._done:
            self._sub_lbl.text  = 'Goal!'
            self._sub_lbl.color = C['success']
        else:
            g_h, g_m = divmod(self._goal, 60)
            g_str = (f'{g_h}h {g_m}m' if g_m else f'{g_h}h') if g_h else f'{g_m}m'
            self._sub_lbl.text  = f'/ {g_str}'
            self._sub_lbl.color = C['text3']

    def _draw(self, *_):
        cx = self.center_x
        cy = self.center_y
        r  = min(self.width, self.height) * 0.34
        if r < 1:
            return
        prg = min(1.0, self._studied / self._goal)
        self.canvas.before.clear()
        with self.canvas.before:
            if self._done:
                Color(*C['success'])
                Line(circle=(cx, cy, r), width=dp(8))
            else:
                Color(*C['card3'])
                Line(circle=(cx, cy, r), width=dp(8))
                if prg > 0.005:
                    Color(*C['cyan'])
                    a_s = 90 - 360 * prg
                    Line(ellipse=(cx - r, cy - r, r * 2, r * 2, a_s, 90),
                         width=dp(8), cap='round')

def make_popup(title, content, sh=(0.88, 0.85)):
    return Popup(title=title, content=content, size_hint=sh,
                 background_color=C['card'], title_color=C['text'],
                 title_size=sp(17), separator_color=C['accent'])

def confirm_popup(title, msg, on_yes):
    body = BoxLayout(orientation='vertical', spacing=dp(14), padding=dp(22))
    _apply_bg(body, C['card'])
    body.add_widget(QLabel(text=msg, size=14, color=C['text2'], halign='center',
                           size_hint_y=None, height=dp(50)))
    row = BoxLayout(spacing=dp(10), size_hint_y=None, height=dp(48))
    p = [None]
    n = QBtn(text='Cancel', bg=C['card3'])
    y = QBtn(text='Delete', bg=C['danger'])
    n.bind(on_press=lambda *_: p[0].dismiss())
    def _yes(*_): p[0].dismiss(); on_yes()
    y.bind(on_press=_yes)
    row.add_widget(n); row.add_widget(y); body.add_widget(row)
    p[0] = make_popup(title, body, (0.62, 0.32)); p[0].open()

def info_popup(title, msg):
    body = BoxLayout(orientation='vertical', spacing=dp(14), padding=dp(22))
    _apply_bg(body, C['card'])
    body.add_widget(QLabel(text=msg, size=13, color=C['text2'], halign='center'))
    p = [None]
    ok = QBtn(text='OK', bg=C['accent'], size_hint_y=None, height=dp(48))
    ok.bind(on_press=lambda *_: p[0].dismiss()); body.add_widget(ok)
    p[0] = make_popup(title, body, (0.72, 0.50)); p[0].open()

def input_popup(title, hint, on_confirm, initial=''):
    body = BoxLayout(orientation='vertical', spacing=dp(12), padding=dp(22))
    _apply_bg(body, C['card'])
    ti = TextInput(text=initial, hint_text=hint, multiline=False,
                   background_color=C['card2'], foreground_color=C['text'],
                   cursor_color=C['accent'], font_size=sp(14),
                   size_hint_y=None, height=dp(46))
    body.add_widget(ti)
    row = BoxLayout(spacing=dp(10), size_hint_y=None, height=dp(48))
    p = [None]
    n = QBtn(text='Cancel', bg=C['card3'])
    y = QBtn(text='OK',     bg=C['accent'])
    n.bind(on_press=lambda *_: p[0].dismiss())
    def _yes(*_):
        v = ti.text.strip()
        if v: p[0].dismiss(); on_confirm(v)
    y.bind(on_press=_yes); ti.bind(on_text_validate=_yes)
    row.add_widget(n); row.add_widget(y); body.add_widget(row)
    p[0] = make_popup(title, body, (0.7, 0.36)); p[0].open()

# ═══════════════════════════════════════════════════════════
# CIRCULAR POMODORO WIDGET  (display only — no controls)
# ═══════════════════════════════════════════════════════════
class CircleTimerWidget(FloatLayout):
    def __init__(self, time_font_scale=1.0, **kw):
        super().__init__(**kw)
        self._time_font_scale = time_font_scale
        self._last_state      = None
        self._dw = Widget()
        self.add_widget(self._dw)
        self._time_lbl  = QLabel(text='--:--',  size=22, bold=True,
                                  halign='center', valign='middle',
                                  size_hint=(None, None))
        self._phase_lbl = QLabel(text='Idle', size=9, color=C['text2'],
                                  halign='center', valign='middle',
                                  size_hint=(None, None))
        # Session label removed — no longer tracking sessions
        for w in (self._time_lbl, self._phase_lbl):
            self.add_widget(w)
        self.bind(pos=self._redraw, size=self._redraw)
        self._redraw_ev = Clock.schedule_interval(self._redraw, 1)

    def _redraw(self, *_):
        cx = self.center_x
        cy = self.center_y
        r  = min(self.width, self.height) * 0.38
        if r < 1: return

        ps  = pomo_state
        # Build a compact snapshot of what would affect the drawing
        cur_state = (
            ps['running'], ps['paused'], ps['is_work'],
            ps['remaining'] // 5,   # bucket to 5-second granularity
            ps['total'],
        )
        if cur_state == self._last_state and not ps['running']:
            return          # nothing changed while idle — skip the canvas work
        self._last_state = cur_state
        raw = ps['remaining'] / max(ps['total'], 1)
        prg = max(0.0, min(1.0, raw))

        if not ps['running'] and not ps['paused']:
            arc_col    = C['card3']
            phase_txt  = 'Idle'
            time_color = C['text2']
        elif ps['is_work']:
            arc_col    = C['danger'] if prg < 0.2 else (C['warning'] if prg < 0.5 else C['accent'])
            phase_txt  = 'Work'
            time_color = C['text']
        else:
            arc_col    = C['success']
            phase_txt  = 'Break'
            time_color = C['success']

        m, s   = divmod(int(ps['remaining']), 60)
        t_txt  = f'{m:02d}:{s:02d}' if (ps['running'] or ps['paused']) else f'{m:02d}:00'

        w = self._dw
        w.canvas.clear()
        with w.canvas:
            Color(arc_col[0], arc_col[1], arc_col[2], 0.10)
            Line(circle=(cx, cy, r + dp(6)), width=dp(5))
            Color(*C['card3'])
            Line(circle=(cx, cy, r), width=dp(9))
            if prg > 0.005 and (ps['running'] or ps['paused']):
                Color(*arc_col)
                a_s = 90 - 360 * prg
                Line(ellipse=(cx - r, cy - r, r * 2, r * 2, a_s, 90),
                     width=dp(9), cap='round')

        fs = sp(22 * self._time_font_scale)
        lw = dp(110 * self._time_font_scale)
        lh = dp(28  * self._time_font_scale)
        self._time_lbl.color     = time_color
        self._time_lbl.text      = t_txt
        self._time_lbl.size      = (lw, lh)
        self._time_lbl.font_size = fs
        self._time_lbl.pos       = (cx - lw / 2, cy - lh / 2 + dp(5))
        self._time_lbl.text_size = (lw, None)

        sh = dp(17)
        self._phase_lbl.text      = phase_txt
        self._phase_lbl.size      = (lw, sh)
        self._phase_lbl.pos       = (cx - lw / 2, cy - lh / 2 - sh + dp(2))
        self._phase_lbl.text_size = (lw, None)


class ActivityOnlyBar(ButtonBehavior, BoxLayout):
    def __init__(self, **kw):
        super().__init__(orientation='horizontal', spacing=dp(10),
                         padding=[dp(12), dp(8)], **kw)
        _apply_bg(self, C['card'], 14)
        self._strip = Widget(size_hint_x=None, width=dp(5))
        self.add_widget(self._strip)
        self._icon = QLabel(text='', size=20, size_hint_x=None,
                            width=dp(26), halign='center', valign='middle')
        self.add_widget(self._icon)
        col = BoxLayout(orientation='vertical', spacing=dp(2), padding=[0, dp(6)])
        self._top = QLabel(text='—', size=15, bold=True, color=C['text'])
        self._top.bind(size=lambda w, v: setattr(w, 'text_size', (v[0], None)))
        self._sub = QLabel(text='', size=10, color=C['text2'],
                           size_hint_y=None, height=dp(18))
        col.add_widget(self._top); col.add_widget(self._sub)
        self.add_widget(col)
        
        _tog = QBtn(text='=', bg=C['card3'], size=16, h=dp(40), radius=8,
                    size_hint_x=None, width=dp(44))
        _tog.bind(on_press=lambda *_: sidebar_ref._toggle_collapse() if sidebar_ref else None)
        self.add_widget(_tog)
        
        self.bind(on_release=self._on_click) # Bind the tap
        bg_schedule('activity_bar', self._rebuild, 30)
        Clock.schedule_once(self._rebuild, 0.5)

    def _rebuild(self, dt=None):
        tb_block = get_current_tb_block()
        if tb_block:
            color = C['success']
            self._icon.text = '!'; self._icon.color = color
            self._top.text  = tb_block.get('name', 'Time Block')
            self._sub.text  = f'NOW (Time-Block)  ·  {tb_block.get("range", "")}'
            _rs(self._strip, color)
            return

        cur = get_current_activity()
        if cur:
            color = C['success']
            self._icon.text = '!'; self._icon.color = color
            self._top.text  = cur.get('activity', '')
            self._sub.text  = f'NOW  ·  {cur.get("time", "")}'
        else:
            now = datetime.now(); upcoming = None
            for _, _, act in get_today_activities():
                s, _ = parse_time_range(act.get('time', ''))
                if s and s > now:
                    upcoming = act; break
            if upcoming:
                color = C['accent']
                self._icon.text = '>'; self._icon.color = color
                self._top.text  = upcoming.get('activity', '')
                self._sub.text  = f'Up next  ·  {upcoming.get("time", "")}'
            else:
                color = C['text3']
                self._icon.text = '–'; self._icon.color = color
                self._top.text  = 'No more activities today'
                self._sub.text  = ''
        _rs(self._strip, color)

    def _on_click(self, *args):
        tb_block = get_current_tb_block()
        if tb_block and sm_ref:
            sm_ref.current = 'current_block'
            s = sm_ref.get_screen('current_block')
            if hasattr(s, 'on_enter_refresh'): s.on_enter_refresh()

# ═══════════════════════════════════════════════════════════
# ROTATING STATUS BAR
# ═══════════════════════════════════════════════════════════
class RotatingStatusBar(BoxLayout):
    INTERVAL = 4.0

    def __init__(self, **kw):
        super().__init__(orientation='horizontal',
                         spacing=dp(10),
                         padding=[dp(12), dp(10)], **kw)
        _apply_bg(self, C['card'], 14)
        self._items = []
        self._idx   = 0
        self._ev    = None

        self._strip = Widget(size_hint_x=None, width=dp(5))
        self.add_widget(self._strip)

        self._icon = QLabel(text='', size=26, size_hint_x=None,
                            width=dp(34), halign='center', valign='middle')
        self.add_widget(self._icon)

        col = BoxLayout(orientation='vertical', spacing=dp(4),
                        padding=[0, dp(8)])
        self._top = QLabel(text='Loading...', size=19, bold=True,
                           color=C['text'], valign='bottom')
        self._top.bind(size=lambda w, v: setattr(w, 'text_size', (v[0], None)))
        self._sub = QLabel(text='', size=12, color=C['text2'],
                           valign='top', size_hint_y=None, height=dp(24))
        col.add_widget(self._top)
        col.add_widget(self._sub)
        self.add_widget(col)

        self._dots = QLabel(text='', size=11, color=C['text3'],
                            size_hint_x=None, width=dp(30),
                            halign='center', valign='middle')
        self.add_widget(self._dots)

        bg_schedule('status_bar_rebuild', self._rebuild, 30)
        Clock.schedule_once(self._rebuild, 0.6)

    def _rebuild(self, dt=None):
        items = []
        today = datetime.now().date()
        exams = sorted(state.get('exams', []),
                       key=lambda e: (datetime.strptime(e['date'], '%Y-%m-%d').date()
                                      if e.get('date') else datetime.max.date()))
        for exam in exams:
            try:
                d  = datetime.strptime(exam['date'], '%Y-%m-%d').date()
                du = (d - today).days
                if du < 0:          # skip exams whose date has already passed
                    continue
                color = exam_urgency_color(du)
                dt_t  = ('TODAY!' if du == 0 else 'Tomorrow' if du == 1
                         else f'{abs(du)}d ago' if du < 0 else f'In {du}d')
                items.append({'icon': 'E', 'top': exam['name'],
                              'sub': f'{dt_t}  ·  {exam["date"]}',
                              'color': color})
            except: pass
        if not items:
            items = [{'icon': '–', 'top': 'No exams', 'sub': 'All clear!', 'color': C['text3']}]
        self._items = items
        if self._idx >= len(items): self._idx = 0
        self._show(self._idx)
        if self._ev: self._ev.cancel()
        if len(items) > 1:
            self._ev = Clock.schedule_interval(self._rotate, self.INTERVAL)

    def _rotate(self, dt):
        if not self._items: return
        self._idx = (self._idx + 1) % len(self._items)
        self._show(self._idx)

    def _show(self, idx):
        if not self._items: return
        item  = self._items[idx]
        color = item['color']
        self._icon.text = item['icon']
        self._icon.color = color
        self._top.text  = item['top']
        self._sub.text  = item['sub']
        self._strip.canvas.clear()
        with self._strip.canvas:
            Color(*color)
            RoundedRectangle(pos=self._strip.pos, size=self._strip.size,
                             radius=[dp(3)])
        _rs(self._strip, color)
        dots = ''.join('*' if i == idx else 'o'
                       for i in range(len(self._items)))
        self._dots.text = dots

def _rs(widget, color):
    widget.canvas.clear()
    with widget.canvas:
        Color(*color)
        RoundedRectangle(pos=widget.pos, size=widget.size, radius=[dp(3)])

def _force_card_color(card, color):
    """Instantly update a Card's background color."""
    card._color = list(color)
    card.canvas.before.clear()
    with card.canvas.before:
        Color(*card._color)
        RoundedRectangle(pos=card.pos, size=card.size, radius=[dp(card._radius)])        

# ═══════════════════════════════════════════════════════════
# STUDY BLOCK HELPERS
# ═══════════════════════════════════════════════════════════
def parse_24h_range(time_str):
    """'07:00 - 09:00' → (start_dt, end_dt, duration_mins) or None."""
    try:
        parts = re.split(r'\s*[-–—]\s*', time_str.strip())
        if len(parts) != 2:
            return None
        def pt(s):
            h, m = map(int, s.strip().split(':'))
            return datetime.now().replace(hour=h, minute=m, second=0, microsecond=0)
        s, e = pt(parts[0]), pt(parts[1])
        dur = int((e - s).total_seconds() / 60)
        if dur <= 0:
            dur += 24 * 60
        return s, e, dur
    except:
        return None

def get_today_study_blocks():
    """All study blocks for today sorted by start time."""
    today = today_name()
    blocks = []
    for routine, days in state.get('study_activities', {}).items():
        for time_str in days.get(today, []):
            parsed = parse_24h_range(time_str)
            if parsed:
                s, e, dur = parsed
                blocks.append({'routine': routine, 'day': today,
                                'time': time_str, 'duration_mins': dur})
    def _key(b):
        try:
            return datetime.strptime(b['time'].split('-')[0].strip(), '%H:%M').time()
        except:
            from datetime import time as _t; return _t.max
    blocks.sort(key=_key)
    return blocks

def _block_sort_key(rec):
    try:
        return datetime.strptime(rec['time'].split('-')[0].strip(), '%H:%M').time()
    except:
        from datetime import time as _t; return _t.max

def get_today_completions():
    """Get/initialise today's study-block completion records."""
    today_str = datetime.now().date().strftime('%Y-%m-%d')
    comps = state.setdefault('study_block_completions', {})
    existing = comps.setdefault(today_str, [])
    active_blocks = get_today_study_blocks()
    active_times = {b['time'] for b in active_blocks}
    existing[:] = [r for r in existing if r['time'] in active_times]
    existing_times = {r['time'] for r in existing}
    for b in get_today_study_blocks():
        if b['time'] not in existing_times:
            existing.append({'routine': b['routine'], 'day': b['day'],
                             'time': b['time'], 'duration_mins': b['duration_mins'],
                             'completed': False, 'filled_mins': 0, 'method': None})
            existing_times.add(b['time'])
    return existing

def _distribute_study_time_to_blocks():
    """Fill today's study blocks sequentially from today_study_time."""
    recs = get_today_completions()
    if not recs:
        return
    remaining = state.get('today_study_time', 0)
    for rec in sorted(recs, key=_block_sort_key):
        if remaining <= 0:
            if not rec['completed']:
                rec['filled_mins'] = 0
            continue
        if rec['completed']:
            remaining = max(0, remaining - rec['duration_mins'])
        else:
            fill = min(remaining, rec['duration_mins'])
            rec['filled_mins'] = fill
            remaining -= fill
            if fill >= rec['duration_mins']:
                rec['completed'] = True
                if not rec.get('method'):
                    rec['method'] = 'normal'

def _cleanup_past_exams():
    """Remove exams whose date has already passed (called at midnight)."""
    today_str = datetime.now().date().strftime('%Y-%m-%d')
    to_remove = [e for e in state['exams'] if e.get('date', '9999') < today_str]
    if to_remove:
        for e in to_remove:
            state['exam_todos'].pop(e.get('id', ''), None)
        state['exams'] = [e for e in state['exams']
                          if e.get('date', '9999') >= today_str]
        save_data(["structure"])

def choice_popup(title, msg, yes_text, no_text, on_yes, on_no=None, danger=False):
    body = BoxLayout(orientation='vertical', spacing=dp(14), padding=dp(22))
    _apply_bg(body, C['card'])
    body.add_widget(QLabel(text=msg, size=13, color=C['text2'], halign='center',
                           size_hint_y=None, height=dp(56)))
    row = BoxLayout(spacing=dp(10), size_hint_y=None, height=dp(48))
    p = [None]
    n_btn = QBtn(text=no_text,  bg=C['card3'])
    y_btn = QBtn(text=yes_text, bg=C['danger'] if danger else C['success'])
    def _no(*_):
        p[0].dismiss()
        if on_no: on_no()
    def _yes(*_):
        p[0].dismiss(); on_yes()
    n_btn.bind(on_press=_no); y_btn.bind(on_press=_yes)
    row.add_widget(n_btn); row.add_widget(y_btn); body.add_widget(row)
    p[0] = make_popup(title, body, (0.76, 0.40)); p[0].open()

# ═══════════════════════════════════════════════════════════
# MAKEUP STUDY TIMER ENGINE
# ═══════════════════════════════════════════════════════════
def makeup_start():
    if not makeup_state['block'] or makeup_state['completed']:
        return
    makeup_state['running'] = True
    makeup_state['paused']  = False
    makeup_state['_wall_time'] = time.time()
    if _mu_clock_ev[0]:
        try: _mu_clock_ev[0].cancel()
        except: pass
    _mu_clock_ev[0] = Clock.schedule_interval(_mu_tick, 1)

def makeup_pause_toggle():
    if not makeup_state['running']:
        return
    if makeup_state['paused']:
        makeup_state['paused'] = False
        makeup_state['_wall_time'] = time.time()
        _mu_clock_ev[0] = Clock.schedule_interval(_mu_tick, 1)
    else:
        makeup_state['paused'] = True
        if _mu_clock_ev[0]:
            try: _mu_clock_ev[0].cancel()
            except: pass
            _mu_clock_ev[0] = None
        _mu_save_partial()

def _mu_save_partial():
    elapsed = makeup_state['total_secs'] - makeup_state['remaining_secs']
    already = makeup_state.get('_saved_secs', 0)
    to_add  = elapsed - already
    if to_add > 0:
        _add_study_time(to_add)
        makeup_state['_saved_secs'] = elapsed

def makeup_stop_and_return():
    global sm_ref
    if _mu_clock_ev[0]:
        try: _mu_clock_ev[0].cancel()
        except: pass
        _mu_clock_ev[0] = None
    _mu_save_partial()
    makeup_state.update(active=False, running=False, paused=True, completed=False,
                        block=None, remaining_secs=0, total_secs=0, _saved_secs=0)
    if sm_ref:
        sm_ref.current = 'pomodoro'
        p = sm_ref.get_screen('pomodoro')
        if hasattr(p, '_refresh_mu_section'):
            Clock.schedule_once(lambda dt: p._refresh_mu_section(), 0.05)

def _mu_tick(dt):
    if makeup_state['paused'] or not makeup_state['running']:
        return
    now = time.time()
    dt_real = now - makeup_state.get('_wall_time', now)
    makeup_state['_wall_time'] = now
    makeup_state['remaining_secs'] = max(0, makeup_state['remaining_secs'] - dt_real)
    if makeup_state['remaining_secs'] <= 0:
        _mu_complete()

def _mu_complete():
    global sm_ref
    if _mu_clock_ev[0]:
        try: _mu_clock_ev[0].cancel()
        except: pass
        _mu_clock_ev[0] = None
    makeup_state['running']   = False
    makeup_state['completed'] = True
    block = makeup_state['block']
    if block:
        block['completed']   = True
        block['method']      = 'makeup'
        block['filled_mins'] = block['duration_mins']
    to_add = makeup_state['total_secs'] - makeup_state.get('_saved_secs', 0)
    if to_add > 0:
        _add_study_time(to_add)
        makeup_state['_saved_secs'] = makeup_state['total_secs']
    save_data(["structure"])
    pomo_state['alert']       = True
    pomo_state['alert_phase'] = 'Study Block Complete!'
    if sm_ref:
        ss = sm_ref.get_screen('screensaver')
        if sm_ref.current != 'screensaver':
            ss._prev_screen = sm_ref.current
        sm_ref.current = 'screensaver'

# ═══════════════════════════════════════════════════════════
# STUDY BLOCK NOTIFICATIONS
# ═══════════════════════════════════════════════════════════
_last_study_block_notif = [None]

def _check_study_block_notification(dt):
    global sm_ref
    if sm_ref is None or sm_ref.current == 'screensaver':
        return
    today = today_name()
    today_str = datetime.now().date().strftime('%Y-%m-%d')
    now = datetime.now()
    recs = get_today_completions()
    rec_map = {r['time']: r for r in recs}
    for routine, days in state.get('study_activities', {}).items():
        for time_str in days.get(today, []):
            parsed = parse_24h_range(time_str)
            if not parsed:
                continue
            s, e, dur = parsed
            if not (s <= now < e):
                continue
            key = f'{today_str}|{routine}|{time_str}'
            if key == _last_study_block_notif[0]:
                return
            rec = rec_map.get(time_str)
            if rec and rec.get('completed'):
                _last_study_block_notif[0] = key
                continue
            _last_study_block_notif[0] = key
            _show_study_block_popup(routine, time_str, dur, rec)
            return

def _show_study_block_popup(routine, time_str, dur_mins, rec):
    h_d, m_d = divmod(dur_mins, 60)
    dur_str = f'{h_d}h {m_d}m' if h_d else f'{m_d}m'
    body = BoxLayout(orientation='vertical', spacing=dp(12), padding=dp(20))
    _apply_bg(body, get_color_from_hex('#06101fff'))
    body.add_widget(QLabel(text='Study Block', size=11, bold=True, color=C['cyan'],
                           halign='center', size_hint_y=None, height=dp(22)))
    body.add_widget(QLabel(text=time_str, size=24, bold=True, halign='center',
                           size_hint_y=None, height=dp(40)))
    body.add_widget(QLabel(text=f'Duration: {dur_str}  ·  {routine}',
                           size=11, color=C['text2'], halign='center',
                           size_hint_y=None, height=dp(22)))
    p = [None]
    row = BoxLayout(spacing=dp(10), size_hint_y=None, height=dp(50))
    d_btn = QBtn(text='Dismiss',              bg=C['card3'],  size=13)
    s_btn = QBtn(text='Start Make-up Timer',  bg=C['cyan'],   size=13)
    def _start_mu(*_):
        p[0].dismiss()
        if rec is not None:
            _activate_makeup_for_block(rec)
    d_btn.bind(on_press=lambda *_: p[0].dismiss())
    s_btn.bind(on_press=_start_mu)
    row.add_widget(d_btn); row.add_widget(s_btn); body.add_widget(row)
    p[0] = make_popup('Study Time!', body, (0.74, 0.46))
    p[0].open()
    Clock.schedule_once(lambda dt2: p[0].dismiss() if p[0] else None, 12)

def _activate_makeup_for_block(rec):
    global sm_ref
    filled = rec.get('filled_mins', 0)
    remaining_needed = max(1, rec['duration_mins'] - filled)
    total_secs = remaining_needed * 60
    makeup_state.update(active=True, block=rec, total_secs=total_secs,
                        remaining_secs=total_secs, running=False, paused=True,
                        completed=False, _saved_secs=0)
    if sm_ref:
        pomo_state['timer_type'] = 'mu'
        sm_ref.current = 'pomodoro'
        pomo = sm_ref.get_screen('pomodoro')
        if hasattr(pomo, '_set_type'):
            Clock.schedule_once(lambda dt: pomo._set_type('mu'), 0.05)
        def _go_ss(dt):
            ss = sm_ref.get_screen('screensaver')
            ss._prev_screen = 'pomodoro'
            sm_ref.current = 'screensaver'
        Clock.schedule_once(_go_ss, 0.25)

# ═══════════════════════════════════════════════════════════
# ACTIVITY NOTIFICATIONS
# ═══════════════════════════════════════════════════════════
_last_notified_key = [None]

def _check_activity_notification(dt):
    global sm_ref
    if sm_ref is None:
        return
    cur = get_current_activity()
    if not cur:
        return
    key = cur.get('time','') + '|' + cur.get('activity','')
    if key == _last_notified_key[0]:
        return
    _last_notified_key[0] = key
    if sm_ref.current == 'screensaver':
        ss = sm_ref.get_screen('screensaver')
        # Don't wake from pomo alert
        if not pomo_state.get('alert', False):
            sm_ref.current = ss._prev_screen or 'today'
    _show_activity_popup(cur)

def _show_activity_popup(activity):
    global sm_ref
    body = BoxLayout(orientation='vertical', spacing=dp(12), padding=dp(20))
    _apply_bg(body, get_color_from_hex('#041a0eff'))
    body.add_widget(QLabel(text='Activity Starting Now',
                           size=13, bold=True, color=C['success'],
                           halign='center', size_hint_y=None, height=dp(26)))
    body.add_widget(QLabel(text=activity.get('activity',''),
                           size=20, bold=True, halign='center',
                           size_hint_y=None, height=dp(38)))
    body.add_widget(QLabel(text=activity.get('time',''),
                           size=12, color=C['text2'],
                           halign='center', size_hint_y=None, height=dp(22)))
    p = [None]
    ok = QBtn(text='Dismiss', bg=C['success'], h=dp(46))
    ok.bind(on_press=lambda *_: p[0].dismiss())
    body.add_widget(ok)
    p[0] = make_popup('Now', body, (0.68, 0.40))
    p[0].open()
    Clock.schedule_once(lambda dt: p[0].dismiss() if p[0] else None, 8)

# ═══════════════════════════════════════════════════════════
# IDLE / SCREENSAVER DETECTION
# ═══════════════════════════════════════════════════════════
_last_touch_time = [0.0]

def _reset_idle(*args):
    _last_touch_time[0] = time.time()

def _idle_check(dt):
    global sm_ref
    if sm_ref is None or sm_ref.current == 'screensaver':
        return
    if time.time() - _last_touch_time[0] > IDLE_TIMEOUT:
        ss = sm_ref.get_screen('screensaver')
        ss._prev_screen = sm_ref.current
        sm_ref.current  = 'screensaver'

# ═══════════════════════════════════════════════════════════
# HOME SCREEN
# ═══════════════════════════════════════════════════════════
class HomeScreen(Screen):
    def __init__(self, **kw):
        super().__init__(name='home', **kw)
        self.root_box = BoxLayout(orientation='vertical')
        _apply_bg(self.root_box, C['bg'])
        self.add_widget(self.root_box)
        self._built = False

    def on_enter_refresh(self):
        if not self._built:
            self._build()
            self._built = True
        self._status._rebuild()

    def _build(self):
        rb = self.root_box
        rb.add_widget(Sp(size_hint_y=None, height=dp(18)))

        act_wrap = BoxLayout(size_hint_y=None, height=dp(110), padding=[dp(12), dp(4)])
        self._activity_bar = ActivityOnlyBar()
        act_wrap.add_widget(self._activity_bar)
        rb.add_widget(act_wrap)

        rb.add_widget(Sp(size_hint_y=None, height=dp(6)))

        mid = BoxLayout(orientation='horizontal', size_hint_y=None,
                height=dp(110), padding=[dp(12), dp(4)])
        self._status = RotatingStatusBar()
        mid.add_widget(self._status)
        rb.add_widget(mid)

        rb.add_widget(Sp(size_hint_y=None, height=dp(8)))

        stats_wrap = BoxLayout(size_hint_y=1,
                               padding=[dp(12), dp(4)])
        stats_col  = BoxLayout(orientation='vertical', spacing=dp(12))

        top_row = BoxLayout(orientation='horizontal', spacing=dp(10),
                            size_hint_y=1)

        # ── Today card — circular progress, FIRST ──
        today_card = Card(color=C['card'], radius=12, pad=dp(6),
                          orientation='vertical', spacing=dp(2))
        self._today_card_ref = today_card
        today_card.add_widget(QLabel(text='TODAY', size=8, color=C['text3'],
                                     halign='center', size_hint_y=None, height=dp(13)))
        self._daily_prog = DailyProgressWidget()
        today_card.add_widget(self._daily_prog)

        # ── Streak card — SECOND ──
        streak_card = Card(color=C['card'], radius=12, pad=dp(10),
                           orientation='vertical', spacing=dp(2))
        
        self._streak_lbl = QLabel(text='--', size=22, bold=True, color=C['warning'],
                                   halign='center', size_hint_y=None, height=dp(32))
        streak_card.add_widget(Sp())
        streak_card.add_widget(QLabel(text='Streak', size=9, color=C['text2'],
                                      halign='center', size_hint_y=None, height=dp(16)))
        self._best_streak_lbl = QLabel(text='', size=8, color=C['text3'],
                                        halign='center', size_hint_y=None, height=dp(14))
        streak_card.add_widget(self._streak_lbl)
        streak_card.add_widget(self._best_streak_lbl)
        streak_card.add_widget(Sp())

        # ── Weekly card — THIRD ──
        weekly_card = Card(color=C['card'], radius=12, pad=dp(10),
                           orientation='vertical', spacing=dp(2))
        self._weekly_lbl = QLabel(text='--', size=18, bold=True, color=C['cyan'],
                                   halign='center', size_hint_y=None, height=dp(28))
        self._weekly_sub_lbl = QLabel(text='', size=8, color=C['text3'],
                                       halign='center', size_hint_y=None, height=dp(14))
        weekly_card.add_widget(Sp())
        weekly_card.add_widget(QLabel(text='This Week', size=9, color=C['text2'],
                                      halign='center', size_hint_y=None, height=dp(16)))
        weekly_card.add_widget(self._weekly_lbl)
        weekly_card.add_widget(self._weekly_sub_lbl)
        weekly_card.add_widget(Sp())

        top_row.add_widget(today_card)
        top_row.add_widget(streak_card)
        top_row.add_widget(weekly_card)
        stats_col.add_widget(top_row)

        # ── Weekly progress bar ──
        bar_card = Card(color=C['card'], radius=10, pad=dp(8),
                        orientation='vertical', spacing=dp(4),
                        size_hint_y=None, height=dp(38))
        bar_header = BoxLayout(orientation='horizontal', size_hint_y=None, height=dp(16))
        goal_row = BoxLayout(orientation='horizontal', size_hint_y=None, height=dp(16))
        goal_row.add_widget(QLabel(text='Weekly Goal Progress', size=9, color=C['text2']))
        edit_btn = QBtn(text='Edit Goal', bg=C['card3'], size=8,
                        h=dp(16), radius=4, size_hint_x=None, width=dp(72))
        edit_btn.bind(on_press=lambda *_: self._edit_goal_dialog())
        goal_row.add_widget(edit_btn)
        bar_header.add_widget(goal_row)
        self._weekly_pct_lbl = QLabel(text='0%', size=9, color=C['cyan'], halign='right')
        bar_header.add_widget(self._weekly_pct_lbl)
        bar_card.add_widget(bar_header)
        self._weekly_bar = QBar(value=0.0, color=C['cyan'])
        bar_card.add_widget(self._weekly_bar)
        stats_col.add_widget(bar_card)

        stats_wrap.add_widget(stats_col)
        rb.add_widget(stats_wrap)

        bg_schedule('home_stats', self._update_stats, 60)
        self._update_stats(0)

    def _update_stats(self, dt):
        today_s = datetime.now().strftime('%Y-%m-%d')
        yest_s  = (datetime.now().date() - timedelta(days=1)).strftime('%Y-%m-%d')

        # ── Streak ──
        streak = state.get('current_streak', 0)
        last_s = state.get('last_streak_date')
        if last_s not in (today_s, yest_s):
            streak = 0
        longest = state.get('longest_streak', 0)
        if hasattr(self, '_streak_lbl'):
            self._streak_lbl.text = f'{streak}d'
        if hasattr(self, '_best_streak_lbl'):
            self._best_streak_lbl.text = f'Best: {longest}d'

        # ── Weekly ──
        goal         = state.get('weekly_goal_hours', 40)
        weekly_mins  = state.get('total_time_studied_this_week', 0)
        weekly_hours = weekly_mins / 60
        pct          = min(1.0, weekly_hours / goal) if goal > 0 else 0.0
        if hasattr(self, '_weekly_lbl'):
            self._weekly_lbl.text = f'{weekly_hours:.1f}h'
        if hasattr(self, '_weekly_sub_lbl'):
            self._weekly_sub_lbl.text = f'{int(pct*100)}% of {goal}h'
        if hasattr(self, '_weekly_bar'):
            self._weekly_bar.set_value(pct)
        if hasattr(self, '_weekly_pct_lbl'):
            self._weekly_pct_lbl.text = f'{int(pct * 100)}%'

        # ── Today / Daily circle ──
        daily_goal_mins = max(1, int(goal * 60 / 7))
        today_mins      = state.get('today_study_time', 0)
        if hasattr(self, '_daily_prog'):
            self._daily_prog.update(today_mins, daily_goal_mins)
        done = today_mins >= daily_goal_mins
        if hasattr(self, '_today_card_ref'):
            _force_card_color(self._today_card_ref,
                              C['green_bg'] if done else C['card'])

    def _edit_goal_dialog(self):
        body = BoxLayout(orientation='vertical', spacing=dp(12), padding=dp(22))
        _apply_bg(body, C['card'])
        body.add_widget(QLabel(text='Set Weekly Study Goal',
                               size=15, bold=True,
                               size_hint_y=None, height=dp(30)))
        body.add_widget(QLabel(text='Minimum 25 min/day counts toward streak',
                               size=10, color=C['text2'],
                               size_hint_y=None, height=dp(20)))
        ti = TextInput(
            text=str(state.get('weekly_goal_hours', 40)),
            hint_text='Hours per week e.g. 40',
            multiline=False,
            background_color=C['card3'], foreground_color=C['text'],
            cursor_color=C['accent'], font_size=sp(14),
            size_hint_y=None, height=dp(46), padding=[dp(10), dp(10)])
        body.add_widget(ti)
        p = [None]
        brow = BoxLayout(spacing=dp(10), size_hint_y=None, height=dp(50))
        cb = QBtn(text='Cancel', bg=C['card3'])
        sb = QBtn(text='Save',   bg=C['success'])
        def _save(*_):
            try:
                val = int(ti.text.strip())
                if val <= 0: raise ValueError
            except ValueError:
                ti.hint_text = 'Enter a positive number'; return
            state['weekly_goal_hours'] = val
            save_data(["settings"])
            self._update_stats(0)
            p[0].dismiss()
        cb.bind(on_press=lambda *_: p[0].dismiss())
        sb.bind(on_press=_save)
        ti.bind(on_text_validate=_save)
        brow.add_widget(cb); brow.add_widget(sb); body.add_widget(brow)
        p[0] = make_popup('Weekly Goal', body, (0.72, 0.48))
        p[0].open()

    def on_pre_enter(self):
        self.on_enter_refresh()

# ═══════════════════════════════════════════════════════════
# SYNC SCREEN
# ═══════════════════════════════════════════════════════════
class SyncScreen(Screen):
    def __init__(self, **kw):
        super().__init__(name='sync', **kw)
        self.root_box = BoxLayout(orientation='vertical')
        _apply_bg(self.root_box, C['bg'])
        self.add_widget(self.root_box)
        self._info_card = None
        self._path_ti   = None
        self._build()

    def _build(self):
        rb = self.root_box
        hdr = BoxLayout(orientation='horizontal', size_hint_y=None, height=dp(58),
                        padding=[dp(14), dp(10)])
        _apply_bg(hdr, C['card2'])
        hdr.add_widget(QLabel(text='Sync  -  Data', size=17, bold=True))
        rb.add_widget(hdr)

        sv   = ScrollView()
        grid = GridLayout(cols=1, spacing=dp(14), padding=[dp(14), dp(14)],
                          size_hint_y=None)
        grid.bind(minimum_height=grid.setter('height'))
        sv.add_widget(grid)

        info = Card(color=get_color_from_hex('#0d1a0eff'), radius=14, pad=dp(14),
                    orientation='vertical', spacing=dp(6),
                    size_hint_y=None, height=dp(130))
        info.add_widget(QLabel(text='Auto-Sync Active', size=15, bold=True,
                               color=C['success']))
        info.add_widget(QLabel(
            text='This tablet auto-imports from the laptop whenever\n'
                 'quilo_import.json is newer than quilo_data.json.\n'
                 'The laptop pushes data here via adb after every save.',
            size=11, color=C['text2']))
        grid.add_widget(info)

        imp = Card(color=C['card'], radius=14, pad=dp(14),
                   orientation='vertical', spacing=dp(10),
                   size_hint_y=None, height=dp(200))
        imp.add_widget(QLabel(text='Force Import  (Laptop -> Tablet)',
                              size=15, bold=True, color=C['accent']))
        imp.add_widget(QLabel(
            text='If auto-sync missed, push from laptop:\n'
                 '  adb push quilo_data.json \\\n'
                 '    /sdcard/Quilo/quilo_import.json\n'
                 '  adb push spaced_repetition.json \\\n'
                 '    /sdcard/Quilo/spaced_repetition_import.json\n'
                 'Then tap Force Import.',
            size=11, color=C['text2']))
        ib = QBtn(text='Force Import Now', bg=C['success'], h=dp(46), radius=10)
        ib.bind(on_press=self._do_import)
        imp.add_widget(ib)
        grid.add_widget(imp)

        self._info_card = Card(color=C['card2'], radius=12, pad=dp(14),
                               orientation='vertical', spacing=dp(4),
                               size_hint_y=None, height=dp(110))
        grid.add_widget(self._info_card)
        self._update_info()
        rb.add_widget(sv)

    def _do_import(self, *_):
        path = (self._path_ti.text.strip() if self._path_ti else IMPORT_FILE) or IMPORT_FILE
        ok, msg = import_from_file(path)
        info_popup('Import ' + ('Complete' if ok else 'Failed'), msg)
        if ok:
            self._update_info()
            _auto_import_sr()
            for n in ['today', 'routines', 'exams', 'activity_sets', 'home', 'spaced_rep']:
                if sm_ref.has_screen(n):
                    s = sm_ref.get_screen(n)
                    if hasattr(s, 'on_enter_refresh'):
                        s.on_enter_refresh()

    def _update_info(self):
        if not self._info_card: return
        self._info_card.clear_widgets()
        self._info_card.add_widget(
            QLabel(text='[i]  Current Data Summary', size=12, bold=True))
        self._info_card.add_widget(QLabel(
            text=(f'  Routines:      {len(state["routines"])}\n'
                  f'  Exams:         {len(state["exams"])}\n'
                  f'  Activity Sets: {len(state["activity_sets"])}\n'
                  f'  Super Sets:    {len(state["super_sets"])}'),
            size=11, color=C['text2']))

    def on_enter_refresh(self): self._update_info()
    def on_pre_enter(self): self._update_info()

# ═══════════════════════════════════════════════════════════
# SELF STUDY SCREEN
# ═══════════════════════════════════════════════════════════
class SelfStudyScreen(Screen):
    def __init__(self, **kw):
        super().__init__(name='self_study', **kw)
        self.root_box = BoxLayout(orientation='vertical')
        _apply_bg(self.root_box, C['bg'])
        self.add_widget(self.root_box)
        self._built = False

    def on_enter_refresh(self):
        if not self._built:
            self._build()
            self._built = True
        self._sync_ui()

    def _build(self):
        rb = self.root_box
        hdr = BoxLayout(orientation='horizontal', size_hint_y=None, height=dp(58),
                        padding=[dp(14), dp(10)])
        _apply_bg(hdr, C['card2'])
        hdr.add_widget(QLabel(text='Self Study Session', size=17, bold=True,
                              color=C['cyan']))
        rb.add_widget(hdr)

        sv    = ScrollView()
        inner = BoxLayout(orientation='vertical', padding=[dp(20), dp(20)],
                          spacing=dp(18), size_hint_y=None)
        inner.bind(minimum_height=inner.setter('height'))
        sv.add_widget(inner)

        tc = Card(color=C['card'], radius=22, pad=dp(24),
                  orientation='vertical', spacing=dp(8),
                  size_hint_y=None, height=dp(170))
        self._time_lbl = QLabel(text='00:00', size=72, bold=True,
                                 color=C['cyan'], halign='center',
                                 size_hint_y=None, height=dp(100))
        self._status_lbl = QLabel(text='Ready to study', size=12,
                                   color=C['text2'], halign='center',
                                   size_hint_y=None, height=dp(22))
        tc.add_widget(self._time_lbl)
        tc.add_widget(self._status_lbl)
        inner.add_widget(tc)

        ctrl = BoxLayout(size_hint_y=None, height=dp(58), spacing=dp(12))
        self._start_btn = QBtn(text='> Start',  bg=C['success'],  size=15, radius=12)
        self._pause_btn = QBtn(text='|| Pause', bg=C['card3'],    size=15, radius=12)
        self._stop_btn  = QBtn(text='[] Stop',  bg=C['card3'],    size=15, radius=12)
        self._start_btn.bind(on_press=lambda *_: self._do_start())
        self._pause_btn.bind(on_press=lambda *_: self._do_pause())
        self._stop_btn.bind(on_press=lambda *_: self._do_stop())
        ctrl.add_widget(self._start_btn)
        ctrl.add_widget(self._pause_btn)
        ctrl.add_widget(self._stop_btn)
        inner.add_widget(ctrl)

        stats = BoxLayout(size_hint_y=None, height=dp(84), spacing=dp(10))
        c1 = Card(color=C['card'], radius=12, pad=dp(10),
                  orientation='vertical', spacing=dp(4))
        c1.add_widget(QLabel(text='Today Total', size=9, color=C['text2'],
                             halign='center', size_hint_y=None, height=dp(18)))
        self._today_lbl = QLabel(text='--', size=20, bold=True, color=C['success'],
                                  halign='center', size_hint_y=None, height=dp(30))
        c1.add_widget(self._today_lbl)

        c2 = Card(color=C['card'], radius=12, pad=dp(10),
                  orientation='vertical', spacing=dp(4))
        c2.add_widget(QLabel(text='This Week', size=9, color=C['text2'],
                             halign='center', size_hint_y=None, height=dp(18)))
        self._week_lbl = QLabel(text='--', size=20, bold=True, color=C['cyan'],
                                 halign='center', size_hint_y=None, height=dp(30))
        c2.add_widget(self._week_lbl)

        stats.add_widget(c1); stats.add_widget(c2)
        inner.add_widget(stats)

        inner.add_widget(QLabel(
            text='The screen will dim after idle — timer keeps running.',
            size=10, color=C['text3'], halign='center',
            size_hint_y=None, height=dp(22)))

        rb.add_widget(sv)
        bg_schedule('ss_tick', self._tick, 1)

    def _do_start(self):
        if study_state['running']:
            return
        study_state['running'] = True
        study_state['paused']  = False
        study_state['_wall']   = time.time()
        self._sync_ui()

    def _do_pause(self):
        if not study_state['running']:
            return
        study_pause_toggle()
        self._sync_ui()

    def _do_stop(self):
        if not study_state['running']:
            return
        elapsed = study_stop_and_save()
        self._sync_ui()
        if elapsed > 0:
            m, s = divmod(elapsed, 60)
            h, m = divmod(m, 60)
            t_str = f'{h}h {m}m {s}s' if h else f'{m}m {s}s'
            info_popup('Session Saved', f'Great work!\nStudied for {t_str}\nAdded to your daily total.')

    def _tick(self, dt):
        # Skip canvas/label work entirely when nothing is running
        if not study_state['running'] or study_state['paused']:
            return
        self._update_display()

    def _elapsed_now(self):
        if study_state['running'] and not study_state['paused']:
            return study_state['elapsed'] + int(time.time() - study_state['_wall'])
        return study_state['elapsed']

    def _update_display(self):
        cur = self._elapsed_now()
        h, rem = divmod(cur, 3600)
        m, s   = divmod(rem, 60)
        txt = f'{h:02d}:{m:02d}:{s:02d}' if h else f'{m:02d}:{s:02d}'
        if hasattr(self, '_time_lbl'):
            self._time_lbl.text = txt

    def _sync_ui(self):
        self._update_display()
        running = study_state['running']
        paused  = study_state['paused']

        if not running:
            self._time_lbl.text  = '00:00'
            self._time_lbl.color = C['cyan']
            self._status_lbl.text  = 'Ready to study'
            self._status_lbl.color = C['text2']
            self._start_btn.text = '> Start';  self._start_btn.set_color(C['success'])
            self._pause_btn.text = '|| Pause'; self._pause_btn.set_color(C['card3'])
            self._stop_btn.set_color(C['card3'])
        elif paused:
            self._time_lbl.color   = C['warning']
            self._status_lbl.text  = 'Paused — tap Resume to continue'
            self._status_lbl.color = C['warning']
            self._start_btn.text = '[ Running ]'; self._start_btn.set_color(C['card3'])
            self._pause_btn.text = '> Resume';    self._pause_btn.set_color(C['success'])
            self._stop_btn.set_color(C['danger'])
        else:
            self._time_lbl.color   = C['cyan']
            self._status_lbl.text  = 'Session in progress...'
            self._status_lbl.color = C['success']
            self._start_btn.text = '[ Running ]'; self._start_btn.set_color(C['card3'])
            self._pause_btn.text = '||  Pause';   self._pause_btn.set_color(C['warning'])
            self._stop_btn.set_color(C['danger'])

        today_mins = state.get('today_study_time', 0)
        th, tm = divmod(int(today_mins), 60)
        self._today_lbl.text = f'{th}h {tm}m' if th else f'{tm}m'
        goal  = state.get('weekly_goal_hours', 40)
        wh    = state.get('total_time_studied_this_week', 0) / 60
        self._week_lbl.text = f'{wh:.1f}/{goal}h'

    def on_pre_enter(self): self.on_enter_refresh()

# ═══════════════════════════════════════════════════════════
# SCREEN SAVER
# ═══════════════════════════════════════════════════════════
class ScreenSaverScreen(Screen):
    def __init__(self, **kw):
        super().__init__(name='screensaver', **kw)
        self._prev_screen   = 'home'
        self._anim_ev       = None
        self._t             = 0.0
        self._last_bg_minute = -1
        root = FloatLayout()

        # ── Background canvas widget ──────────────────────────
        self._bg = Widget(size_hint=(1, 1), pos_hint={'x': 0, 'y': 0})
        root.add_widget(self._bg)

        # ── Normal screensaver: big centered clock ────────────
        self._clock_lbl = QLabel(
            text='', size=96, bold=True,
            color=get_color_from_hex('#e8f4ffff'),
            halign='center', valign='middle',
            size_hint=(None, None), width=dp(480), height=dp(120),
            pos_hint={'center_x': 0.5, 'center_y': 0.56})
        root.add_widget(self._clock_lbl)

        self._date_lbl = QLabel(
            text='', size=18, color=get_color_from_hex('#7aa8ccff'),
            halign='center', valign='middle',
            size_hint=(None, None), width=dp(380), height=dp(34),
            pos_hint={'center_x': 0.5, 'center_y': 0.42})
        root.add_widget(self._date_lbl)

        self._tap_lbl = QLabel(
            text='Tap to wake', size=10, color=C['text3'],
            halign='center', valign='middle',
            size_hint=(None, None), width=dp(280), height=dp(22),
            pos_hint={'center_x': 0.5, 'y': 0.03})
        root.add_widget(self._tap_lbl)

        # ── Pomo screensaver: large circle ────────────────────
        self._pomo_circle = CircleTimerWidget(
            time_font_scale=2.0,
            size_hint=(None, None), width=dp(420), height=dp(420),
            pos_hint={'center_x': 0.5, 'center_y': 0.52},
            opacity=0)
        root.add_widget(self._pomo_circle)

        self._pomo_hint = QLabel(
            text='Tap to return', size=10, color=C['text3'],
            halign='center', valign='middle',
            size_hint=(None, None), width=dp(280), height=dp(20),
            pos_hint={'center_x': 0.5, 'y': 0.03},
            opacity=0)
        root.add_widget(self._pomo_hint)

        self._pomo_pause_btn = QBtn(
            text='||  Pause', bg=C['warning'], size=14, radius=12,
            h=dp(54), size_hint_x=None, width=dp(210),
            pos_hint={'center_x': 0.5, 'center_y': 0.16},
            opacity=0, disabled=True)
        self._pomo_pause_btn.bind(on_press=lambda *_: self._pomo_do_pause())
        root.add_widget(self._pomo_pause_btn)

        # ── Self-study screensaver: timer + controls ──────────
        self._ss_time_lbl = QLabel(
            text='00:00', size=80, bold=True, color=C['cyan'],
            halign='center', valign='middle',
            size_hint=(None, None), width=dp(420), height=dp(110),
            pos_hint={'center_x': 0.5, 'center_y': 0.62},
            opacity=0)
        root.add_widget(self._ss_time_lbl)

        self._ss_status_lbl = QLabel(
            text='Studying...', size=13, color=C['text2'],
            halign='center', valign='middle',
            size_hint=(None, None), width=dp(300), height=dp(28),
            pos_hint={'center_x': 0.5, 'center_y': 0.48},
            opacity=0)
        root.add_widget(self._ss_status_lbl)

        self._ss_pause_btn = QBtn(
            text='||  Pause', bg=C['warning'], size=14, radius=12,
            h=dp(54), size_hint_x=None, width=dp(158),
            pos_hint={'center_x': 0.34, 'center_y': 0.34},
            opacity=0, disabled=True)
        self._ss_pause_btn.bind(on_press=lambda *_: self._ss_do_pause())
        root.add_widget(self._ss_pause_btn)

        self._ss_stop_btn = QBtn(
            text='[] Stop+Save', bg=C['danger'], size=14, radius=12,
            h=dp(54), size_hint_x=None, width=dp(158),
            pos_hint={'center_x': 0.66, 'center_y': 0.34},
            opacity=0, disabled=True)
        self._ss_stop_btn.bind(on_press=lambda *_: self._ss_do_stop())
        root.add_widget(self._ss_stop_btn)

        # ══════════════════════════════════════════════════════
        # MISSING MAKE-UP STUDY OVERLAY (FIX)
        # ══════════════════════════════════════════════════════
        self._mu_draw = Widget(
            size_hint=(None, None), width=dp(400), height=dp(400),
            pos_hint={'center_x': 0.5, 'center_y': 0.56}, opacity=0)
        root.add_widget(self._mu_draw)

        self._mu_ss_time_lbl = QLabel(
            text='00:00', size=44, bold=True, color=C['cyan'],
            halign='center', valign='middle',
            size_hint=(None, None), width=dp(420), height=dp(110),
            pos_hint={'center_x': 0.5, 'center_y': 0.56}, opacity=0)
        root.add_widget(self._mu_ss_time_lbl)

        self._mu_ss_block_lbl = QLabel(
            text='', size=12, color=C['text2'],
            halign='center', valign='middle',
            size_hint=(None, None), width=dp(400), height=dp(24),
            pos_hint={'center_x': 0.5, 'center_y': 0.65}, opacity=0)
        root.add_widget(self._mu_ss_block_lbl)

        self._mu_ss_status_lbl = QLabel(
            text='Studying...', size=14, color=C['success'],
            halign='center', valign='middle',
            size_hint=(None, None), width=dp(300), height=dp(30),
            pos_hint={'center_x': 0.5, 'center_y': 0.35}, opacity=0)
        root.add_widget(self._mu_ss_status_lbl)

        self._mu_ss_start_btn = QBtn(
            text='|| Pause', bg=C['warning'], size=14, radius=12,
            h=dp(54), size_hint_x=None, width=dp(158),
            pos_hint={'center_x': 0.34, 'center_y': 0.24},
            opacity=0, disabled=True)
        self._mu_ss_start_btn.bind(on_press=lambda *_: self._mu_ss_do_start())
        root.add_widget(self._mu_ss_start_btn)

        self._mu_ss_return_btn = QBtn(
            text='Return', bg=C['card3'], size=14, radius=12,
            h=dp(54), size_hint_x=None, width=dp(158),
            pos_hint={'center_x': 0.66, 'center_y': 0.24},
            opacity=0, disabled=True)
        self._mu_ss_return_btn.bind(on_press=lambda *_: self._mu_ss_do_return())
        root.add_widget(self._mu_ss_return_btn)

        # ── Pomo ALERT ────────────────────────────────────────
        self._alert_phase_lbl = QLabel(
            text='', size=30, bold=True, color=(1, 1, 1, 1),
            halign='center', valign='middle',
            size_hint=(None, None), width=dp(500), height=dp(60),
            pos_hint={'center_x': 0.5, 'center_y': 0.64}, opacity=0)
        root.add_widget(self._alert_phase_lbl)

        self._alert_time_lbl = QLabel(
            text='00:00', size=110, bold=True, color=(1, 1, 1, 1),
            halign='center', valign='middle',
            size_hint=(None, None), width=dp(500), height=dp(160),
            pos_hint={'center_x': 0.5, 'center_y': 0.44}, opacity=0)
        root.add_widget(self._alert_time_lbl)

        self._alert_tap_lbl = QLabel(
            text='Tap anywhere to dismiss', size=13, color=(1, 0.5, 0.5, 1),
            halign='center', valign='middle',
            size_hint=(None, None), width=dp(400), height=dp(28),
            pos_hint={'center_x': 0.5, 'y': 0.06}, opacity=0)
        root.add_widget(self._alert_tap_lbl)

        self._ss_clock_lbl = QLabel(
            text='', size=15, bold=False, color=get_color_from_hex('#7fa8c8ff'),
            halign='center', valign='middle',
            size_hint=(None, None), width=dp(260), height=dp(26),
            pos_hint={'center_x': 0.5, 'y': 0.93}, opacity=0)
        root.add_widget(self._ss_clock_lbl)

        self.add_widget(root)

    def _pomo_do_pause(self):
        global sm_ref
        if sm_ref and sm_ref.has_screen('pomodoro'):
            sm_ref.get_screen('pomodoro')._toggle_pause()
        # Button text/color syncs on next _update tick automatically       

    # ── Self-study button handlers in screensaver ─────────────
    def _ss_do_pause(self):
        global sm_ref
        study_pause_toggle()
        paused = study_state['paused']
        self._ss_pause_btn.text = '> Resume' if paused else '|| Pause'
        self._ss_pause_btn.set_color(C['success'] if paused else C['warning'])
        self._ss_status_lbl.text  = 'Paused' if paused else 'Studying...'
        self._ss_status_lbl.color = C['warning'] if paused else C['text2']
        self._ss_time_lbl.color   = C['warning'] if paused else C['cyan']

    def _ss_do_stop(self):
        global sm_ref
        elapsed = study_stop_and_save()
        if sm_ref:
            sm_ref.current = 'self_study'
            s = sm_ref.get_screen('self_study')
            if hasattr(s, '_sync_ui'):
                Clock.schedule_once(lambda dt: s._sync_ui(), 0.05)
            if elapsed > 0:
                m, sec = divmod(elapsed, 60)
                h, m   = divmod(m, 60)
                t_str  = f'{h}h {m}m' if h else f'{m}m {sec}s'
                Clock.schedule_once(
                    lambda dt, ts=t_str: info_popup('Session Saved',
                        f'Great work!\nStudied for {ts}'), 0.2)

    def _mu_ss_do_start(self):
        if makeup_state['running'] and not makeup_state['paused']:
            makeup_pause_toggle()
        else:
            if makeup_state['running']:
                makeup_pause_toggle()   # resume
            else:
                makeup_start()

    def _mu_ss_do_return(self):
        global sm_ref
        if sm_ref:
            sm_ref.current = 'pomodoro'
            p = sm_ref.get_screen('pomodoro')
            if hasattr(p, '_refresh_mu_section'):
                Clock.schedule_once(lambda dt: p._refresh_mu_section(), 0.1)

    def _update(self, dt):
        self._t += dt
        w = self._bg.width  or 1
        h = self._bg.height or 1

        # ── Pomo ALERT — highest priority ─────────────────────────────
        alert = pomo_state.get('alert', False)
        if alert:
            if self._last_vis_key != 'alert':
                self._last_vis_key = 'alert'
                for wgt in (self._clock_lbl, self._date_lbl, self._tap_lbl,
                            self._pomo_circle, self._pomo_hint,
                            self._ss_time_lbl, self._ss_status_lbl,
                            self._ss_pause_btn, self._ss_stop_btn,
                            self._pomo_pause_btn):
                    wgt.opacity  = 0
                self._ss_pause_btn.disabled  = True
                self._ss_stop_btn.disabled   = True
                self._pomo_pause_btn.disabled = True
                self._alert_phase_lbl.opacity = 1
                self._alert_time_lbl.opacity  = 1
                self._alert_tap_lbl.opacity   = 1

            flash_on = int(self._t * 1.5) % 2 == 0
            self._alert_phase_lbl.text = pomo_state.get('alert_phase', '')
            # Clock still shows during alert
            now = datetime.now()
            self._ss_clock_lbl.text    = get_efficient_time()
            self._ss_clock_lbl.opacity = 1
            self._bg.canvas.clear()
            with self._bg.canvas:
                Color(0.55, 0.0, 0.0, 1) if flash_on else Color(0.0, 0.0, 0.0, 1)
                Rectangle(pos=self._bg.pos, size=(w, h))
            return

        # ── Determine mode ─────────────────────────────────────────────
        mu_active  = makeup_state.get('active', False)
        self_study = study_state['running'] or study_state['paused']
        pomo       = pomo_state['running']  or pomo_state['paused']
        vis_key    = 'mu' if mu_active else (
                     'ss' if self_study else ('pm' if pomo else 'clk'))

        # ── Visibility — only update widgets when mode actually changes ─
        if vis_key != self._last_vis_key:
            self._last_vis_key = vis_key
            self._alert_phase_lbl.opacity = 0
            self._alert_time_lbl.opacity  = 0
            self._alert_tap_lbl.opacity   = 0

            mu_v  = vis_key == 'mu'
            ss_v  = vis_key == 'ss'
            pm_v  = vis_key == 'pm'
            clk_v = vis_key == 'clk'

            self._ss_time_lbl.opacity    = 1 if ss_v else 0
            self._ss_status_lbl.opacity  = 1 if ss_v else 0
            self._ss_pause_btn.opacity   = 1 if ss_v else 0
            self._ss_stop_btn.opacity    = 1 if ss_v else 0
            self._ss_pause_btn.disabled  = not ss_v
            self._ss_stop_btn.disabled   = not ss_v

            self._pomo_circle.opacity     = 1 if pm_v else 0
            self._pomo_hint.opacity       = 1 if pm_v else 0
            self._pomo_pause_btn.opacity  = 1 if pm_v else 0
            self._pomo_pause_btn.disabled = not pm_v

            self._clock_lbl.opacity = 1 if clk_v else 0
            self._date_lbl.opacity  = 1 if clk_v else 0
            self._tap_lbl.opacity   = 1 if clk_v else 0

            self._mu_draw.opacity           = 1 if mu_v else 0
            self._mu_ss_time_lbl.opacity    = 1 if mu_v else 0
            self._mu_ss_block_lbl.opacity   = 1 if mu_v else 0
            self._mu_ss_status_lbl.opacity  = 1 if mu_v else 0
            self._mu_ss_start_btn.opacity   = 1 if mu_v else 0
            self._mu_ss_return_btn.opacity  = 1 if mu_v else 0
            self._mu_ss_start_btn.disabled  = not mu_v
            self._mu_ss_return_btn.disabled = not mu_v

            self._ss_clock_lbl.opacity = 1 if (ss_v or pm_v or mu_v) else 0
            if vis_key == 'clk':
                self._last_bg_minute = -1

        # ── Pause-button label (cheap string compare) ──────────────────
        if vis_key == 'pm':
            new_txt = '>  Resume' if pomo_state['paused'] else '||  Pause'
            if self._pomo_pause_btn.text != new_txt:
                self._pomo_pause_btn.text = new_txt
                self._pomo_pause_btn.set_color(
                    C['success'] if pomo_state['paused'] else C['warning'])

        # ── Per-mode dynamic content ────────────────────────────────────
        now = datetime.now()

        if vis_key == 'ss':
            # Self-study elapsed timer
            cur = (study_state['elapsed'] + int(time.time() - study_state['_wall'])
                   if study_state['running'] and not study_state['paused']
                   else study_state['elapsed'])
            h2, rem = divmod(cur, 3600); m2, s2 = divmod(rem, 60)
            self._ss_time_lbl.text = (f'{h2:02d}:{m2:02d}:{s2:02d}' if h2
                                      else f'{m2:02d}:{s2:02d}')
            if not study_state['paused']:
                self._ss_status_lbl.text  = 'Studying...'
                self._ss_time_lbl.color   = C['cyan']
                self._ss_pause_btn.text   = '||  Pause'
                self._ss_pause_btn.set_color(C['warning'])
            # Compact clock (top)
            self._ss_clock_lbl.text = get_efficient_time()

        elif vis_key == 'pm':
            # Compact clock (top)
            self._ss_clock_lbl.text = get_efficient_time()
        elif vis_key == 'mu':
            mu_w = self._mu_draw
            cx = mu_w.x + mu_w.width  / 2
            cy = mu_w.y + mu_w.height / 2
            r  = min(mu_w.width, mu_w.height) * 0.40
            total       = makeup_state['total_secs']
            rem         = makeup_state['remaining_secs']
            remain_frac = max(0.0, min(1.0, rem / total)) if total > 0 else 1.0
            arc_col = (C['success'] if makeup_state.get('completed') else
                       C['danger']  if remain_frac < 0.20 else
                       C['warning'] if remain_frac < 0.50 else C['cyan'])
            mu_w.canvas.clear()
            with mu_w.canvas:
                Color(*C['card3'])
                Line(circle=(cx, cy, r), width=dp(9))
                if remain_frac > 0.005:
                    Color(*arc_col)
                    a_s = 90 - 360 * (1.0 - remain_frac)
                    Line(ellipse=(cx-r, cy-r, r*2, r*2, a_s, 90),
                         width=dp(9), cap='round')
            h2, r2 = divmod(int(rem), 3600); m2, s2 = divmod(r2, 60)
            self._mu_ss_time_lbl.text  = (f'{h2:02d}:{m2:02d}:{s2:02d}' if h2
                                           else f'{m2:02d}:{s2:02d}')
            self._mu_ss_time_lbl.color = arc_col
            blk = makeup_state.get('block')
            if blk:
                dh, dm = divmod(blk['duration_mins'], 60)
                ds = f'{dh}h {dm}m' if dh else f'{dm}m'
                self._mu_ss_block_lbl.text = f'{blk["time"]}  ·  {ds}  ·  {blk["routine"]}'
            run_v, pau_v = makeup_state['running'], makeup_state['paused']
            if makeup_state.get('completed'):
                self._mu_ss_status_lbl.text  = 'Block Complete!  Tap to return.'
                self._mu_ss_status_lbl.color = C['success']
            elif not run_v:
                self._mu_ss_status_lbl.text  = 'Tap Start to begin'
                self._mu_ss_status_lbl.color = C['text3']
            elif pau_v:
                self._mu_ss_status_lbl.text  = 'Paused'
                self._mu_ss_status_lbl.color = C['warning']
            else:
                self._mu_ss_status_lbl.text  = 'Studying...'
                self._mu_ss_status_lbl.color = C['success']
            new_lbl = ('||  Pause' if (run_v and not pau_v) else
                       ('>  Resume' if (run_v and pau_v) else '>  Start'))
            if self._mu_ss_start_btn.text != new_lbl:
                self._mu_ss_start_btn.text = new_lbl
                self._mu_ss_start_btn.set_color(
                    C['warning'] if (run_v and not pau_v) else C['success'])
            self._ss_clock_lbl.text = get_efficient_time()
        else:
            # Plain-clock mode: big centered time + date
            self._clock_lbl.text = get_efficient_time()
            self._date_lbl.text  = now.strftime('%d %B, %Y')

        # ── Background ─────────────────────────────────────────────────────
        if vis_key == 'clk':
            if self._anim_ev.timeout != 1.0:
                self._anim_ev.timeout = 1.0
            cur_minute = datetime.now().minute
            if cur_minute != self._last_bg_minute:
                self._last_bg_minute = cur_minute
                self._bg.canvas.clear()
                with self._bg.canvas:
                    strips  = 50
                    strip_h = h / strips
                    for i in range(strips):
                        t_val = (i / (strips - 1)) ** 1.6
                        Color(0.10*(1-t_val), 0.22*(1-t_val), 0.38*(1-t_val), 1)
                        Rectangle(pos=(self._bg.x, self._bg.y + h - (i+1)*strip_h),
                                  size=(w, strip_h + 1))
            # else: minute unchanged — leave canvas alone, gradient stays
        else:
            if self._anim_ev.timeout != 0.5:
                self._anim_ev.timeout = 0.5
            self._bg.canvas.clear()
            with self._bg.canvas:
                Color(0, 0, 0, 1)
                Rectangle(pos=self._bg.pos, size=(w, h))

    def on_touch_down(self, touch):
        global sm_ref
        _reset_idle()

        # ── Pomo alert: dismiss flash, return to pomodoro screen
        if pomo_state.get('alert', False):
            pomo_state['alert'] = False
            if sm_ref:
                sm_ref.current = self._prev_screen or 'pomodoro'
            return True

        # ── Makeup active ─────────────────────────────────────
        if makeup_state.get('active', False) and not pomo_state.get('alert', False):
            consumed = super().on_touch_down(touch)
            if not consumed and sm_ref:
                sm_ref.current = 'pomodoro'
                p = sm_ref.get_screen('pomodoro')
                if hasattr(p, '_refresh_mu_section'):
                    Clock.schedule_once(lambda dt: p._refresh_mu_section(), 0.1)
            return True

        # ── Self-study running: touch goes to self_study screen
        if study_state['running'] or study_state['paused']:
            consumed = super().on_touch_down(touch)
            if not consumed and sm_ref:
                sm_ref.current = 'self_study'
            return True

        # ── Pomo running (not alert, not self-study): let buttons consume first ──
        if (pomo_state['running'] or pomo_state['paused']) and not (study_state['running'] or study_state['paused']):
            consumed = super().on_touch_down(touch)
            if not consumed and sm_ref:
                sm_ref.current = self._prev_screen or 'pomodoro'
            return True


        # ── Normal screensaver wake ───────────────────────────
        if sm_ref:
            sm_ref.current = self._prev_screen or 'home'
        if _sr_pending_nudge[0]:
            _sr_pending_nudge[0] = False
            Clock.schedule_once(lambda dt: _show_sr_nudge_if_due(), 1.5)
        return True


    def on_pre_enter(self):
        global sm_ref
        self._t            = 0.0
        self._last_vis_key = None   # tracks which visibility branch is active
        self._last_bg_minute = -1
        suspend_bg()

        if sm_ref and sm_ref.has_screen('home'):
            h = sm_ref.get_screen('home')
            if hasattr(h, '_status') and h._status._ev:
                try: h._status._ev.cancel()
                except: pass
                h._status._ev = None

        if not getattr(self._pomo_circle, '_redraw_ev', None):
            self._pomo_circle._redraw_ev = Clock.schedule_interval(
                self._pomo_circle._redraw, 1)

        if self._anim_ev:
            self._anim_ev.cancel()
            self._anim_ev = None

        self._anim_ev = Clock.schedule_interval(self._update, 1.0)

    def on_pre_leave(self):
        """Always cancel the animation when navigating away."""
        if self._anim_ev:
            self._anim_ev.cancel()
            self._anim_ev = None
        self._bg.canvas.clear()

# ═══════════════════════════════════════════════════════════
# SIDEBAR
# ═══════════════════════════════════════════════════════════
class Sidebar(BoxLayout):
    NAV = [
        ('Today',         'today',        C['success']),
        ('Study Timer',   'pomodoro',     C['purple']),
        ('Spaced Rep',    'spaced_rep',   C['purple']),
        ('Exam Todos',    'exams',        C['warning']),
        ('Time-Block',    'time_block',   C['accent']),
        ('Block Study',   'block_study',  C['accent2']),
    ]

    def __init__(self, sm, **kw):
        super().__init__(orientation='vertical', size_hint_x=None, width=dp(195),
                         padding=[dp(10), dp(12)], spacing=dp(6), **kw)
        self.sm = sm
        _apply_bg(self, C['sidebar'])
        self._btns = {}
        self._collapsed = False
        self._build()

    def _build(self):
        self._logo_btn = logo_btn = QBtn(text='', bg=C['card2'], h=dp(80), radius=14)
        def _logo_press(*_):
            global sm_ref
            if self._collapsed or (sm_ref and sm_ref.current == 'home'):
                self._toggle_collapse()
            else:
                self.go('home', C['text3'])
        logo_btn.bind(on_press=_logo_press)

        if os.path.exists(LOGO_FILE):
            fl = FloatLayout(size=logo_btn.size, pos=logo_btn.pos)
            img = Image(source=LOGO_FILE,
                        pos_hint={'center_x': .5, 'center_y': .5},
                        size_hint=(None, None), size=(dp(56), dp(56)))
            fl.add_widget(img)
            logo_btn.add_widget(fl)
            def _sync_fl(btn, *_):
                fl.pos  = btn.pos
                fl.size = btn.size
            logo_btn.bind(pos=_sync_fl, size=_sync_fl)
        else:
            logo_btn.text      = 'QUILO'
            logo_btn.font_size = sp(20)
            logo_btn.bold      = True
            logo_btn.color     = C['accent']
        self.add_widget(logo_btn)
        self._time_lbl = QLabel(text='', size=16, bold=True,
                                color=C['text'], halign='center',
                                size_hint_y=None, height=dp(22))
        self._date_lbl = QLabel(text='', size=11, color=C['text2'],
                                halign='center', size_hint_y=None, height=dp(18))
        self.add_widget(self._time_lbl)
        self.add_widget(self._date_lbl)
        self.add_widget(Sp(size_hint_y=None, height=dp(6)))
        self.add_widget(Divider())

        for label, name, color in self.NAV:
            btn = QBtn(text=label, bg=C['card2'],
                       size=12, bold=False, h=dp(50), radius=10)
            btn.bind(on_press=lambda b, n=name, c=color: self.go(n, c))
            self.add_widget(btn); self._btns[name] = btn

        self.add_widget(Sp())

        ss_lbl = QLabel(text='Screensaver', size=8, color=C['text3'],
                        halign='center', size_hint_y=None, height=dp(14))
        self.add_widget(ss_lbl)
        ss_row = BoxLayout(size_hint_y=None, height=dp(38), spacing=dp(5))
        _mode  = state.get('screensaver_mode', 'normal')
        self._ss_x = QBtn(text='Off', bg=C['danger']  if _mode == 'disabled' else C['card3'],
                          size=11, h=dp(36), radius=8)
        self._ss_n = QBtn(text='On',  bg=C['accent']  if _mode != 'disabled' else C['card3'],
                          size=11, h=dp(36), radius=8)
        def _set_ss(m):
            state['screensaver_mode'] = m; save_data(["settings"])
            self._ss_x.set_color(C['danger'] if m == 'disabled' else C['card3'])
            self._ss_n.set_color(C['accent'] if m != 'disabled' else C['card3'])
        self._ss_x.bind(on_press=lambda *_: _set_ss('disabled'))
        self._ss_n.bind(on_press=lambda *_: _set_ss('normal'))
        ss_row.add_widget(self._ss_x); ss_row.add_widget(self._ss_n)
        self._collapsible_bottom = [ss_lbl, ss_row]
        self.add_widget(ss_row)

        self._last_date = datetime.now().date()

        bg_schedule('sidebar_tick', self._tick, 1)
        self._tick(0)

    def _toggle_collapse(self):
        self._collapsed = not self._collapsed
        if self._collapsed:
            self.width   = 0
            self.opacity = 0
        else:
            self.width   = dp(195)
            self.opacity = 1
            self._logo_btn.opacity = 1; self._logo_btn.disabled = False
            self._time_lbl.opacity = 1; self._date_lbl.opacity  = 1
            for btn in self._btns.values():
                btn.opacity = 1; btn.disabled = False
            for w in getattr(self, '_collapsible_bottom', []):
                w.opacity = 1

    def _tick(self, dt):
        now  = datetime.now()
        self._time_lbl.text = get_efficient_time()
        self._date_lbl.text = now.strftime('%a %d %b')

        # Midnight rollover — catches it within 1 second of the day change
        today = now.date()
        if today != self._last_date:
            self._last_date = today
            check_daily_reset()
            check_weekly_reset()
            _sr_process_missed()
            global sm_ref
            if sm_ref:
                for n in ('home', 'pomodoro'):
                    if sm_ref.has_screen(n):
                        s = sm_ref.get_screen(n)
                        if hasattr(s, '_update_stats'):
                            s._update_stats(0)
                        if hasattr(s, 'on_enter_refresh'):
                            s.on_enter_refresh()

    def go(self, name, color):
        for n, btn in self._btns.items():
            btn.set_color(C['card2']); btn.bold = False
        if name in self._btns:
            self._btns[name].set_color(color); self._btns[name].bold = True
        if self.sm.has_screen(name):
            self.sm.current = name
            s = self.sm.get_screen(name)
            if hasattr(s, 'on_enter_refresh'): s.on_enter_refresh()

# ═══════════════════════════════════════════════════════════
# TODAY SCREEN
# ═══════════════════════════════════════════════════════════
class TodayScreen(Screen):
    def __init__(self, **kw):
        super().__init__(name='today', **kw)
        self.root_box = BoxLayout(orientation='vertical')
        _apply_bg(self.root_box, C['bg'])
        self.add_widget(self.root_box)

    def on_enter_refresh(self):
        self.root_box.clear_widgets()
        t   = today_name()
        now = datetime.now()
        hdr = BoxLayout(orientation='horizontal', size_hint_y=None, height=dp(58),
                        padding=[dp(16), dp(10)], spacing=dp(10))
        _apply_bg(hdr, C['card2'])
        hdr.add_widget(QLabel(text=f'Today  -  {t}', size=17, bold=True))
        hdr.add_widget(QLabel(text=now.strftime('%B %d'), size=12, color=C['text2'],
                              halign='right', size_hint_x=None, width=dp(90)))
        tog_btn = QBtn(text='Routines', bg=C['card3'], size=11,
                       h=dp(38), radius=8, size_hint_x=None, width=dp(100))
        tog_btn.bind(on_press=lambda *_: self._toggle_dialog())
        hdr.add_widget(tog_btn)
        self.root_box.add_widget(hdr)
        sv   = ScrollView()
        grid = GridLayout(cols=1, spacing=dp(6), padding=[dp(10), dp(10)],
                          size_hint_y=None)
        grid.bind(minimum_height=grid.setter('height')); sv.add_widget(grid)
        acts = get_today_activities()
        if not acts:
            e = Card(color=C['card'], size_hint_y=None, height=dp(130), orientation='vertical')
            e.add_widget(QLabel(text='No activities scheduled today.',
                                size=15, color=C['text2'], halign='center'))
            grid.add_widget(e)
        else:
            for routine, src, activity in acts:
                self._make_row(grid, routine, src, activity)

        # ── Mini to-dos (synced from Quilo mini) ─────────────────────
        task_todos = [(i, t) for i, t in enumerate(state.get('mini_todos', []))
                      if 'task' in t]
        sep = Card(color=C['card2'], size_hint_y=None, height=dp(36),
                   pad=dp(8), orientation='vertical')
        sep.add_widget(QLabel(text='To-Dos', size=12, bold=True,
                              color=C['text2'], halign='left'))
        grid.add_widget(sep)

        from kivy.uix.textinput import TextInput
        add_row = Card(color=C['card'], radius=12, pad=dp(8),
                       orientation='horizontal', spacing=dp(8),
                       size_hint_y=None, height=dp(56))
        ti = TextInput(hint_text='Add a to-do...', multiline=False,
                       size_hint_x=None, width=dp(240),
                       foreground_color=C['text'], background_color=C['card3'],
                       font_size=dp(14), padding=[dp(8), dp(8)])
        add_row.add_widget(ti)
        def _do_add(*_):
            import re
            t_raw = ti.text.strip()
            if t_raw:
                recurrence = None
                lower = t_raw.lower()
                if (lower.endswith(' everyday') or lower.endswith(' every day') or
                        lower.endswith(' daily') or ' @everyday' in lower or ' / everyday' in lower):
                    recurrence = 'daily'
                    # strip the recurrence token from the task text
                    t = re.sub(r'(?i)\s*(?:@|/|;)?\s*(every ?day|daily)\s*$', '', t_raw).strip()
                else:
                    t = t_raw
                todo = {'task': t, 'completed': False}
                if recurrence:
                    todo['recurrence'] = recurrence
                state.setdefault('mini_todos', []).append(todo)
                save_data(['todos'])
                self.on_enter_refresh()
        add_btn = QBtn(text='Add', bg=C['accent'], size=14,
                       h=dp(40), radius=8, size_hint_x=None, width=dp(60))
        add_btn.bind(on_press=_do_add)
        add_row.add_widget(add_btn)
        ti.bind(on_text_validate=_do_add)
        grid.add_widget(add_row)

        if task_todos:
            for idx, todo in task_todos:
                self._make_todo_row(grid, idx, todo)

        self.root_box.add_widget(sv)

    def _make_todo_row(self, parent, idx, todo):
        done = todo.get('completed', False)
        row = Card(color=C['card'], radius=12, pad=dp(12),
                   orientation='horizontal', spacing=dp(10),
                   size_hint_y=None, height=dp(64))
        chk = QBtn(text='Done' if done else '[ ]',
                   bg=C['success'] if done else C['card3'],
                   size=18, h=dp(44), radius=8, size_hint_x=None, width=dp(50))
        def _tog(b, i=idx):
            state['mini_todos'][i]['completed'] = not state['mini_todos'][i].get('completed', False)
            b.text = 'Done' if state['mini_todos'][i]['completed'] else '[ ]'
            b.set_color(C['success'] if state['mini_todos'][i]['completed'] else C['card3'])
            save_data(['todos'])
        chk.bind(on_press=_tog)
        row.add_widget(chk)
        info = BoxLayout(orientation='vertical', spacing=dp(2))
        task_txt = todo.get('task', '')
        info.add_widget(QLabel(
            text=task_txt, size=14, bold=True,
            color=C['text3'] if done else C['text'],
            size_hint_y=None, height=dp(22)))
        dl = todo.get('deadline', '')
        rec = todo.get('recurrence', '')
        if rec == 'daily':
            info.add_widget(QLabel(text='Daily', size=10, color=C['warning'],
                                   size_hint_y=None, height=dp(16)))
        if dl:
            try:
                dl_d = datetime.strptime(dl, '%Y-%m-%d').date()
                days = (dl_d - datetime.now().date()).days
                if days < 0:
                    sub, col = f'{abs(days)}d overdue', C['danger']
                elif days == 0:
                    sub, col = 'Due today', C['warning']
                else:
                    sub, col = f'Due in {days}d', C['text2']
                info.add_widget(QLabel(text=sub, size=10, color=col,
                                       size_hint_y=None, height=dp(16)))
            except Exception:
                pass
        row.add_widget(info)

        delete_btn = QBtn(text='X', bg=C['danger'], size=18,
                          h=dp(44), radius=8, size_hint_x=None, width=dp(44))
        def _delete(*_args, i=idx):
            if 0 <= i < len(state.get('mini_todos', [])):
                state['mini_todos'].pop(i)
                save_data(['todos'])
                self.on_enter_refresh()
        delete_btn.bind(on_press=_delete)
        row.add_widget(delete_btn)
        parent.add_widget(row)

    def _make_row(self, parent, routine, src, activity):
        time_str = activity.get('time','')
        act_name = resolve_activity_name(activity)
        is_now   = is_current_time(time_str)
        done     = activity.get('completed', False)
        row = Card(color=C['green_bg'] if is_now else C['card'],
                   radius=12, pad=dp(12), orientation='horizontal',
                   spacing=dp(10), size_hint_y=None, height=dp(74))
        chk = QBtn(text='Done' if done else '[ ]',
                   bg=C['success'] if done else C['card3'],
                   size=20, h=dp(48), radius=8, size_hint_x=None, width=dp(50))
        def _tog(b, a=activity):
            a['completed'] = not a.get('completed', False)
            b.text = 'Done' if a['completed'] else '[ ]'
            b.set_color(C['success'] if a['completed'] else C['card3'])
            save_data(["structure"])
        chk.bind(on_press=_tog); row.add_widget(chk)
        info = BoxLayout(orientation='vertical', spacing=dp(3))
        info.add_widget(QLabel(text=act_name, size=15, bold=True,
                               size_hint_y=None, height=dp(24)))
        sub = f'! NOW  -  {time_str}' if is_now else time_str
        info.add_widget(QLabel(text=sub, size=11,
                               color=C['warning'] if is_now else C['text2'],
                               size_hint_y=None, height=dp(18)))
        info.add_widget(QLabel(text=f'{routine} > {src}', size=10,
                               color=C['text3'], size_hint_y=None, height=dp(16)))
        row.add_widget(info)
        if is_now:
            badge = Card(color=C['success2'], radius=8, pad=dp(6),
                         size_hint_x=None, width=dp(52), orientation='vertical')
            badge.add_widget(QLabel(text='NOW', size=9, bold=True,
                                    color=C['text'], halign='center'))
            row.add_widget(badge)
        parent.add_widget(row)

    def _toggle_dialog(self):
        body = BoxLayout(orientation='vertical', spacing=dp(10), padding=dp(20))
        _apply_bg(body, C['card'])
        body.add_widget(QLabel(text='Enable / Disable Routines',
                               size=15, bold=True,
                               size_hint_y=None, height=dp(30)))
        body.add_widget(QLabel(
            text='Only enabled routines show in Today view.\nChanges sync to laptop on next save.',
            size=10, color=C['text2'],
            size_hint_y=None, height=dp(32)))
        p = [None]
        sv = ScrollView()
        sg = GridLayout(cols=1, spacing=dp(8), size_hint_y=None, padding=[0, dp(4)])
        sg.bind(minimum_height=sg.setter('height'))
        sv.add_widget(sg)

        enabled_map = state.setdefault('routines_enabled', {})

        def _refresh():
            sg.clear_widgets()
            for routine in state['routines']:
                is_on = enabled_map.get(routine, True)
                row   = BoxLayout(orientation='horizontal',
                                  size_hint_y=None, height=dp(46), spacing=dp(10))
                _apply_bg(row, C['card2'], 8)
                row.add_widget(QLabel(text=routine, size=13, bold=True,
                                      size_hint_y=None, height=dp(46),
                                      valign='middle'))
                tb = QBtn(text='ON' if is_on else 'OFF',
                          bg=C['success'] if is_on else C['card3'],
                          size=12, h=dp(38), radius=8,
                          size_hint_x=None, width=dp(68))
                def _tog(b, r=routine):
                    cur = state.setdefault('routines_enabled', {}).get(r, True)
                    state['routines_enabled'][r] = not cur
                    if not state['routines_enabled'][r]:
                        _ensure_one_routine_enabled(r)
                    save_data(["structure"])
                    _refresh()
                    self.on_enter_refresh()
                tb.bind(on_press=_tog)
                row.add_widget(tb)
                sg.add_widget(row)

        _refresh()
        body.add_widget(sv)
        cb = QBtn(text='Close', bg=C['card3'], size_hint_y=None, height=dp(46))
        cb.bind(on_press=lambda *_: p[0].dismiss())
        body.add_widget(cb)
        p[0] = make_popup('Routine Visibility', body, (0.78, 0.70))
        p[0].open()

    def on_pre_enter(self): self.on_enter_refresh()

# ═══════════════════════════════════════════════════════════
# ROUTINES SCREEN
# ═══════════════════════════════════════════════════════════
class RoutinesScreen(Screen):
    def __init__(self, **kw):
        super().__init__(name='routines', **kw)
        self.root_box = BoxLayout(orientation='vertical')
        _apply_bg(self.root_box, C['bg'])
        self.add_widget(self.root_box)

    def on_enter_refresh(self):
        self.root_box.clear_widgets()
        hdr = BoxLayout(orientation='horizontal', size_hint_y=None, height=dp(58),
                        padding=[dp(14), dp(10)], spacing=dp(10))
        _apply_bg(hdr, C['card2'])
        hdr.add_widget(QLabel(text='My Routines', size=17, bold=True))
        nb = QBtn(text='+ New Routine', bg=C['accent'], size_hint_x=None, width=dp(140), size=12)
        nb.bind(on_press=lambda *_: self._new_dialog())
        hdr.add_widget(nb); self.root_box.add_widget(hdr)
        sv   = ScrollView()
        grid = GridLayout(cols=1, spacing=dp(8), padding=[dp(10), dp(10)], size_hint_y=None)
        grid.bind(minimum_height=grid.setter('height')); sv.add_widget(grid)
        if not state['routines']:
            e = Card(color=C['card'], size_hint_y=None, height=dp(140), orientation='vertical')
            e.add_widget(QLabel(text='No routines yet.\nTap "+ New Routine" to get started.',
                                size=14, color=C['text2'], halign='center'))
            grid.add_widget(e)
        else:
            for r in state['routines']:
                self._make_card(grid, r)
        self.root_box.add_widget(sv)

    def _make_card(self, parent, routine):
        enabled_map = state.setdefault('routines_enabled', {})
        is_on = enabled_map.get(routine, True)

        card = Card(color=C['card'], radius=14, pad=dp(14),
                    orientation='horizontal', spacing=dp(10),
                    size_hint_y=None, height=dp(84))
        info = BoxLayout(orientation='vertical', spacing=dp(6))
        info.add_widget(QLabel(text=routine, size=16, bold=True))
        info.add_widget(QLabel(
            text=f'{len(state["routine_schedules"].get(routine,{}))} days/groups  -  '
                 f'{len(state["day_groups"].get(routine,[]))} groups',
            size=11, color=C['text2']))
        card.add_widget(info)

        btns = BoxLayout(spacing=dp(8), size_hint_x=None, width=dp(240))

        tb = QBtn(text='ON' if is_on else 'OFF',
                  bg=C['success'] if is_on else C['card3'],
                  size=12, radius=8)
        def _tog(b, r=routine):
            cur = state.setdefault('routines_enabled', {}).get(r, True)
            state['routines_enabled'][r] = not cur
            if not state['routines_enabled'][r]:
                _ensure_one_routine_enabled(r)
            save_data(["structure"])
            self.on_enter_refresh()
        tb.bind(on_press=_tog)

        ob = QBtn(text='Open',   bg=C['accent'], size=12)
        db = QBtn(text='Delete', bg=C['danger'], size=12)
        ob.bind(on_press=lambda *_, r=routine: self._open(r))
        db.bind(on_press=lambda *_, r=routine: confirm_popup(
            'Delete', f'Delete "{r}"?', lambda: self._delete(r)))
        btns.add_widget(tb); btns.add_widget(ob); btns.add_widget(db)
        card.add_widget(btns)
        parent.add_widget(card)

    def _open(self, name):
        state['current_routine'] = name; save_data()
        s = sm_ref.get_screen('weekly'); s.on_enter_refresh()
        sm_ref.current = 'weekly'

    def _delete(self, name):
        state['routines']          = [r for r in state['routines'] if r != name]
        state['routine_schedules'].pop(name, None)
        state['day_groups'].pop(name, None)
        if state['current_routine'] == name: state['current_routine'] = None
        save_data(["structure"]); self.on_enter_refresh()

    def _new_dialog(self):
        input_popup('New Routine', 'e.g. Fall 2025, Weekly...', self._create)

    def _create(self, name):
        if name and name not in state['routines']:
            state['routines'].append(name)
            state['routine_schedules'].setdefault(name, {})
            state['day_groups'].setdefault(name, [])
            state['current_routine'] = name
            save_data(["structure"]); self.on_enter_refresh()

    def on_pre_enter(self): self.on_enter_refresh()

# ═══════════════════════════════════════════════════════════
# WEEKLY SCREEN
# ═══════════════════════════════════════════════════════════
class WeeklyScreen(Screen):
    def __init__(self, **kw):
        super().__init__(name='weekly', **kw)
        self.root_box = BoxLayout(orientation='vertical')
        self.sel_days = set()
        _apply_bg(self.root_box, C['bg'])
        self.add_widget(self.root_box)

    def on_enter_refresh(self):
        self.root_box.clear_widgets(); self.sel_days = set()
        r = state['current_routine']
        if not r: return
        hdr = BoxLayout(orientation='horizontal', size_hint_y=None, height=dp(58),
                        padding=[dp(10), dp(8)], spacing=dp(8))
        _apply_bg(hdr, C['card2'])
        bb = QBtn(text='< Back', bg=C['card3'], size_hint_x=None, width=dp(90), size=12)
        bb.bind(on_press=lambda *_: setattr(sm_ref, 'current', 'routines'))
        hdr.add_widget(bb)
        hdr.add_widget(QLabel(text=f'{r}', size=16, bold=True))
        gb = QBtn(text='Group Selected', bg=C['purple'], size_hint_x=None, width=dp(140), size=11)
        gb.bind(on_press=lambda *_: self._group_dialog())
        hdr.add_widget(gb); self.root_box.add_widget(hdr)
        hint = QLabel(text='Select 2+ days with the circle buttons then tap "Group Selected"',
                      size=9, color=C['text3'], halign='center',
                      size_hint_y=None, height=dp(20))
        self.root_box.add_widget(hint)
        sv   = ScrollView()
        grid = GridLayout(cols=2, spacing=dp(10), padding=[dp(10), dp(8)], size_hint_y=None)
        grid.bind(minimum_height=grid.setter('height')); sv.add_widget(grid)
        t         = today_name()
        groups    = state['day_groups'].get(r, [])
        grpd_days = {d for _, ds in groups for d in ds}
        for gname, days in groups:
            self._make_group_card(grid, gname, days, t in days)
        for day in DAY_NAMES:
            if day not in grpd_days:
                self._make_day_card(grid, day, day == t)
        self.root_box.add_widget(sv)

    def _make_day_card(self, parent, day, is_today):
        r    = state['current_routine']
        acts = state['routine_schedules'].get(r, {}).get(day, [])
        card = Card(color=C['green_bg'] if is_today else C['card'],
                    radius=14, pad=dp(12), orientation='vertical',
                    spacing=dp(6), size_hint_y=None, height=dp(190))
        tr = BoxLayout(orientation='horizontal', size_hint_y=None, height=dp(34))
        tr.add_widget(QLabel(text=day, size=14, bold=True,
                             color=C['success'] if is_today else C['accent']))
        if is_today:
            tr.add_widget(QLabel(text='TODAY', size=9, bold=True, color=C['success'],
                                 size_hint_x=None, width=dp(46), halign='right'))
        sel_st  = [day in self.sel_days]
        sel_btn = QBtn(text='[ ]', bg=C['card3'], size=12, h=dp(30), radius=6,
                       size_hint_x=None, width=dp(40))
        def _tog(b, d=day, s=sel_st):
            s[0] = not s[0]
            if s[0]: self.sel_days.add(d); b.text='[+]'; b.set_color(C['accent'])
            else:    self.sel_days.discard(d); b.text='[ ]'; b.set_color(C['card3'])
        sel_btn.bind(on_press=_tog); tr.add_widget(sel_btn)
        card.add_widget(tr); card.add_widget(Divider())
        prev = BoxLayout(orientation='vertical', spacing=dp(2), size_hint_y=1)
        if not acts:
            prev.add_widget(QLabel(text='No activities', size=10, color=C['text3']))
        else:
            done = sum(1 for a in acts if a.get('completed'))
            prev.add_widget(QLabel(text=f'{done}/{len(acts)} done', size=10, color=C['text2']))
            for a in acts[:4]:
                is_now = is_today and is_current_time(a.get('time',''))
                sym = '!' if is_now else ('v' if a.get('completed') else 'o')
                clr = C['warning'] if is_now else (C['success'] if a.get('completed') else C['text3'])
                prev.add_widget(QLabel(text=f'{sym} {a.get("activity","")[:16]}',
                                       size=10, color=clr))
            if len(acts) > 4:
                prev.add_widget(QLabel(text=f'+{len(acts)-4} more...', size=10, color=C['text3']))
        card.add_widget(prev)
        ob = QBtn(text='Open', bg=C['accent'], size=12, h=dp(38), radius=8)
        ob.bind(on_press=lambda *_, d=day: self._open_day(d))
        card.add_widget(ob); parent.add_widget(card)

    def _make_group_card(self, parent, gname, days, is_today):
        r    = state['current_routine']
        acts = state['routine_schedules'].get(r, {}).get(gname, [])
        card = Card(color=C['green_bg'] if is_today else get_color_from_hex('#140b2aff'),
                    radius=14, pad=dp(12), orientation='vertical',
                    spacing=dp(6), size_hint_y=None, height=dp(190))
        tr = BoxLayout(orientation='horizontal', size_hint_y=None, height=dp(34))
        tr.add_widget(QLabel(text=f'[G] {gname}', size=14, bold=True,
                             color=C['success'] if is_today else C['purple']))
        days_str = ' '.join(d[:2] for d in days) + (' *' if is_today else '')
        tr.add_widget(QLabel(text=days_str, size=10, color=C['text2'], halign='right'))
        card.add_widget(tr); card.add_widget(Divider())
        prev = BoxLayout(orientation='vertical', spacing=dp(2), size_hint_y=1)
        if not acts:
            prev.add_widget(QLabel(text='No activities', size=10, color=C['text3']))
        else:
            done = sum(1 for a in acts if a.get('completed'))
            prev.add_widget(QLabel(text=f'{done}/{len(acts)} done', size=10, color=C['text2']))
            for a in acts[:4]:
                is_now = is_today and is_current_time(a.get('time',''))
                sym = '!' if is_now else 'o'
                clr = C['warning'] if is_now else C['text3']
                prev.add_widget(QLabel(text=f'{sym} {a.get("activity","")[:16]}',
                                       size=10, color=clr))
            if len(acts) > 4:
                prev.add_widget(QLabel(text=f'+{len(acts)-4} more...', size=10, color=C['text3']))
        card.add_widget(prev)
        brow = BoxLayout(spacing=dp(6), size_hint_y=None, height=dp(38))
        ob = QBtn(text='Open',    bg=C['accent'], size=12, h=dp(36), radius=8)
        ub = QBtn(text='Ungroup', bg=C['danger'], size=11, h=dp(36), radius=8)
        ob.bind(on_press=lambda *_, g=gname: self._open_day(g))
        ub.bind(on_press=lambda *_, g=gname: self._ungroup(g))
        brow.add_widget(ob); brow.add_widget(ub); card.add_widget(brow)
        parent.add_widget(card)

    def _open_day(self, name):
        s = sm_ref.get_screen('day_editor'); s.current_day = name
        s.on_enter_refresh(); sm_ref.current = 'day_editor'

    def _ungroup(self, gname):
        r = state['current_routine']
        state['day_groups'][r] = [(n,d) for n,d in state['day_groups'].get(r,[]) if n != gname]
        save_data(["structure"]); self.on_enter_refresh()

    def _group_dialog(self):
        if len(self.sel_days) < 2: return
        input_popup('Group Name', f'Name for: {", ".join(sorted(self.sel_days))}',
                    self._create_group)

    def _create_group(self, name):
        r = state['current_routine']
        state['day_groups'].setdefault(r, []).append((name, list(self.sel_days)))
        save_data(["structure"]); self.on_enter_refresh()

    def on_pre_enter(self): self.on_enter_refresh()

# ═══════════════════════════════════════════════════════════
# DAY EDITOR
# ═══════════════════════════════════════════════════════════
class DayEditorScreen(Screen):
    def __init__(self, **kw):
        super().__init__(name='day_editor', **kw)
        self.current_day = None
        self.root_box    = BoxLayout(orientation='vertical')
        _apply_bg(self.root_box, C['bg'])
        self.add_widget(self.root_box)

    def on_enter_refresh(self):
        self.root_box.clear_widgets()
        r = state['current_routine']; day = self.current_day
        if not r or not day: return
        state['routine_schedules'].setdefault(r, {}).setdefault(day, [])
        acts = state['routine_schedules'][r][day]
        hdr = BoxLayout(orientation='horizontal', size_hint_y=None, height=dp(58),
                        padding=[dp(10), dp(8)], spacing=dp(8))
        _apply_bg(hdr, C['card2'])
        bb = QBtn(text='< Back', bg=C['card3'], size_hint_x=None, width=dp(90), size=12)
        bb.bind(on_press=lambda *_: [save_data(), setattr(sm_ref, 'current', 'weekly')])
        hdr.add_widget(bb)
        t_badge = '  [TODAY]' if day == today_name() else ''
        hdr.add_widget(QLabel(text=f'Edit: {day}{t_badge}', size=16, bold=True))
        ab = QBtn(text='+ Add Activity', bg=C['success'], size_hint_x=None, width=dp(140), size=12)
        ab.bind(on_press=lambda *_: self._add_dialog(acts))
        hdr.add_widget(ab); self.root_box.add_widget(hdr)
        ch = BoxLayout(orientation='horizontal', size_hint_y=None, height=dp(32),
                       padding=[dp(12), dp(4)])
        _apply_bg(ch, C['card3'])
        ch.add_widget(QLabel(text='OK', size=12, color=C['text2'],
                             size_hint_x=None, width=dp(40), halign='center'))
        ch.add_widget(QLabel(text='Time', size=12, bold=True, color=C['text2'],
                             size_hint_x=None, width=dp(160)))
        ch.add_widget(QLabel(text='Activity', size=12, bold=True, color=C['text2']))
        ch.add_widget(Sp(size_hint_x=None, width=dp(50)))
        self.root_box.add_widget(ch)
        sv   = ScrollView()
        rows = GridLayout(cols=1, spacing=dp(4), padding=[dp(8), dp(6)], size_hint_y=None)
        rows.bind(minimum_height=rows.setter('height')); sv.add_widget(rows)
        def sk(a):
            s, _ = parse_time_range(a.get('time',''))
            return s or datetime.max
        acts.sort(key=sk)
        for i, act in enumerate(acts):
            self._make_row(rows, act, i, acts)
        if not acts:
            rows.add_widget(QLabel(text='No activities yet.  Tap "+ Add Activity" to start.',
                                   size=13, color=C['text2'], halign='center',
                                   size_hint_y=None, height=dp(60)))
        self.root_box.add_widget(sv)

    def _make_row(self, parent, activity, idx, acts):
        is_now = is_current_time(activity.get('time',''))
        done   = activity.get('completed', False)
        row    = BoxLayout(orientation='horizontal', size_hint_y=None, height=dp(60),
                           padding=[dp(10), dp(7)], spacing=dp(8))
        _apply_bg(row, C['green_bg'] if is_now else C['card'], 8)
        chk = QBtn(text='Done' if done else '[ ]',
                   bg=C['success'] if done else C['card3'],
                   size=18, h=dp(44), radius=8, size_hint_x=None, width=dp(44))
        def _tog(b, a=activity):
            a['completed'] = not a.get('completed', False)
            b.text = 'Done' if a['completed'] else '[ ]'
            b.set_color(C['success'] if a['completed'] else C['card3']); save_data(["structure"])
        chk.bind(on_press=_tog); row.add_widget(chk)
        if is_now:
            nb = Card(color=C['warning2'], radius=6, pad=dp(4),
                      size_hint_x=None, width=dp(38), orientation='vertical')
            nb.add_widget(QLabel(text='!', size=16, halign='center'))
            row.add_widget(nb)
        ti = TextInput(text=activity.get('time',''), hint_text='08:00-10:00',
                       multiline=False, background_color=C['card3'],
                       foreground_color=C['text'], cursor_color=C['accent'],
                       font_size=sp(12), size_hint_x=None, width=dp(150), padding=[dp(8),dp(8)])
        def _st(w, focused, a=activity):
            if not focused: a['time'] = w.text.strip(); save_data(["structure"])
        ti.bind(focus=_st); row.add_widget(ti)
        ai = TextInput(text=activity.get('activity',''), hint_text='Activity name...',
                       multiline=False, background_color=C['card3'],
                       foreground_color=C['text'], cursor_color=C['accent'],
                       font_size=sp(12), padding=[dp(8),dp(8)])
        def _sa(w, focused, a=activity):
            if not focused:
                a['activity'] = w.text.strip(); a.pop('_resolved', None); save_data(["structure"])
        ai.bind(focus=_sa); row.add_widget(ai)
        db = QBtn(text='X', bg=C['danger'], size=16, h=dp(44), radius=8,
                  size_hint_x=None, width=dp(46))
        def _del(b, i=idx, al=acts):
            if i < len(al): al.pop(i); save_data(); self.on_enter_refresh()
        db.bind(on_press=_del); row.add_widget(db); parent.add_widget(row)

    def _add_dialog(self, acts):
        body = BoxLayout(orientation='vertical', spacing=dp(10), padding=dp(20))
        _apply_bg(body, C['card'])
        body.add_widget(QLabel(text='Time  (e.g. 08:00-10:00)', size=12, color=C['text2'],
                               size_hint_y=None, height=dp(22)))
        tt = TextInput(hint_text='08:00-10:00', multiline=False,
                       background_color=C['card3'], foreground_color=C['text'],
                       cursor_color=C['accent'], font_size=sp(14),
                       size_hint_y=None, height=dp(44), padding=[dp(10),dp(10)])
        body.add_widget(tt)
        body.add_widget(QLabel(text='Activity name', size=12, color=C['text2'],
                               size_hint_y=None, height=dp(22)))
        at = TextInput(hint_text='e.g. School, Gym, Read...', multiline=False,
                       background_color=C['card3'], foreground_color=C['text'],
                       cursor_color=C['accent'], font_size=sp(14),
                       size_hint_y=None, height=dp(44), padding=[dp(10),dp(10)])
        body.add_widget(at)
        if state['activity_sets']:
            body.add_widget(QLabel(text='Or pick an Activity Set:', size=11, color=C['text2'],
                                   size_hint_y=None, height=dp(20)))
            sv = ScrollView(size_hint_y=None, height=dp(70))
            sg = GridLayout(cols=1, size_hint_y=None, spacing=dp(4))
            sg.bind(minimum_height=sg.setter('height')); sv.add_widget(sg)
            for sn in state['activity_sets']:
                sb = QBtn(text=sn, bg=C['purple2'], size=12, h=dp(34), radius=6)
                sb.bind(on_press=lambda b, n=sn: setattr(at, 'text', n))
                sg.add_widget(sb)
            body.add_widget(sv)
        p = [None]
        brow = BoxLayout(spacing=dp(10), size_hint_y=None, height=dp(48))
        cb = QBtn(text='Cancel', bg=C['card3']); ab = QBtn(text='Add', bg=C['success'])
        def _add(*_):
            a = at.text.strip()
            if a:
                acts.append({'time': tt.text.strip(), 'activity': a, 'completed': False})
                save_data(["structure"]); p[0].dismiss(); self.on_enter_refresh()
        cb.bind(on_press=lambda *_: p[0].dismiss()); ab.bind(on_press=_add)
        brow.add_widget(cb); brow.add_widget(ab); body.add_widget(brow)
        p[0] = make_popup('Add Activity', body, (0.82, 0.80)); p[0].open()

    def on_pre_enter(self):
        if self.current_day: self.on_enter_refresh()

# ═══════════════════════════════════════════════════════════
# POMODORO SCREEN
# ═══════════════════════════════════════════════════════════
class PomodoroScreen(Screen):
    def __init__(self, **kw):
        super().__init__(name='pomodoro', **kw)
        self._event = None
        self.root_box = BoxLayout(orientation='vertical')
        _apply_bg(self.root_box, C['bg'])
        self.add_widget(self.root_box)
        self._build()

    def _build(self):
        self.root_box.clear_widgets()

        hdr = Card(color=C['card2'], radius=0, pad=dp(12),
                   orientation='horizontal', size_hint_y=None, height=dp(58))
        hdr.add_widget(QLabel(text='Pomodoro Timer', size=17, bold=True))
        self.root_box.add_widget(hdr)

        sv    = ScrollView()
        inner = BoxLayout(orientation='vertical', padding=[dp(20), dp(14)],
                          spacing=dp(14), size_hint_y=None)
        inner.bind(minimum_height=inner.setter('height'))
        sv.add_widget(inner)

        # ── Timer type selector ───────────────────────────────
        tr = BoxLayout(size_hint_y=None, height=dp(50), spacing=dp(10))
        self._b25 = QBtn(text='25 / 5',    bg=C['accent'], size=13, radius=10)
        self._b50 = QBtn(text='50 / 10',   bg=C['card3'],  size=13, radius=10)
        self._bss = QBtn(text='Self Study', bg=C['card3'],  size=13, radius=10)
        self._bcu = QBtn(text='Custom',    bg=C['card3'],  size=13, radius=10)
        self._b25.bind(on_press=lambda *_: self._set_type('25/5'))
        self._b50.bind(on_press=lambda *_: self._set_type('50/10'))
        self._bss.bind(on_press=lambda *_: self._set_type('ss'))
        self._bcu.bind(on_press=lambda *_: self._show_custom_timer_dialog())
        tr.add_widget(self._b25); tr.add_widget(self._b50); tr.add_widget(self._bss); tr.add_widget(self._bcu)
        inner.add_widget(tr)

        tr2 = BoxLayout(size_hint_y=None, height=dp(46), spacing=dp(10))
        self._bmu = QBtn(text='Make-up Study', bg=C['card3'], size=13, radius=10)
        self._bmu.bind(on_press=lambda *_: self._set_type('mu'))
        tr2.add_widget(self._bmu)
        inner.add_widget(tr2)

        # ── Pomodoro section ──────────────────────────────────
        self._pomo_section = BoxLayout(orientation='vertical', spacing=dp(10),
                                       size_hint_y=None, height=dp(310))
        self._pl = QLabel(text='Work Session', size=16, bold=True,
                          color=C['accent'], halign='center',
                          size_hint_y=None, height=dp(30))
        tc = Card(color=C['card'], radius=20, pad=dp(20),
                  orientation='vertical', size_hint_y=None, height=dp(170))
        self._tl = QLabel(text='25:00', size=72, bold=True, color=C['text'], halign='center')
        tc.add_widget(self._tl)
        self._prl = QLabel(text='Work', size=12, color=C['text2'],
                           halign='center', size_hint_y=None, height=dp(24))
        ctrl = BoxLayout(size_hint_y=None, height=dp(56), spacing=dp(10))
        self._sb = QBtn(text='> Start',  bg=C['success'], size=15, radius=12)
        self._pb = QBtn(text='|| Pause', bg=C['warning'], size=15, radius=12)
        self._rb = QBtn(text='Reset',    bg=C['card3'],   size=15, radius=12)
        self._sb.bind(on_press=self._start)
        self._pb.bind(on_press=self._toggle_pause)
        self._rb.bind(on_press=lambda *_: self._reset())
        ctrl.add_widget(self._sb); ctrl.add_widget(self._pb); ctrl.add_widget(self._rb)
        for w in (self._pl, tc, self._prl, ctrl):
            self._pomo_section.add_widget(w)
        inner.add_widget(self._pomo_section)

        # ── Self Study section ────────────────────────────────
        self._ss_section = BoxLayout(orientation='vertical', spacing=dp(10),
                                     size_hint_y=None, height=0, opacity=0)
        ss_tc = Card(color=C['card'], radius=20, pad=dp(20),
                     orientation='vertical', size_hint_y=None, height=dp(120))
        self._ss_time_lbl2   = QLabel(text='00:00', size=56, bold=True, color=C['cyan'],
                                      halign='center', size_hint_y=None, height=dp(80))
        self._ss_status_lbl2 = QLabel(text='Ready', size=10, color=C['text2'],
                                      halign='center', size_hint_y=None, height=dp(22))
        ss_tc.add_widget(self._ss_time_lbl2); ss_tc.add_widget(self._ss_status_lbl2)
        ss_ctrl = BoxLayout(size_hint_y=None, height=dp(56), spacing=dp(10))
        self._ss_start_btn = QBtn(text='> Start',  bg=C['success'], size=15, radius=12)
        self._ss_pause_btn = QBtn(text='|| Pause', bg=C['card3'],   size=15, radius=12)
        self._ss_stop_btn  = QBtn(text='[] Stop',  bg=C['card3'],   size=15, radius=12)
        self._ss_start_btn.bind(on_press=lambda *_: self._ss_start())
        self._ss_pause_btn.bind(on_press=lambda *_: self._ss_pause())
        self._ss_stop_btn.bind(on_press=lambda *_: self._ss_stop())
        ss_ctrl.add_widget(self._ss_start_btn); ss_ctrl.add_widget(self._ss_pause_btn); ss_ctrl.add_widget(self._ss_stop_btn)
        ss_stats = BoxLayout(size_hint_y=None, height=dp(60), spacing=dp(10))
        c1 = Card(color=C['card'], radius=10, pad=dp(8), orientation='vertical', spacing=dp(2))
        c1.add_widget(QLabel(text='Today', size=8, color=C['text2'], halign='center', size_hint_y=None, height=dp(16)))
        self._ss_today_lbl = QLabel(text='--', size=17, bold=True, color=C['success'], halign='center')
        c1.add_widget(self._ss_today_lbl)
        c2 = Card(color=C['card'], radius=10, pad=dp(8), orientation='vertical', spacing=dp(2))
        c2.add_widget(QLabel(text='This Week', size=8, color=C['text2'], halign='center', size_hint_y=None, height=dp(16)))
        self._ss_week_lbl = QLabel(text='--', size=17, bold=True, color=C['cyan'], halign='center')
        c2.add_widget(self._ss_week_lbl)
        ss_stats.add_widget(c1); ss_stats.add_widget(c2)
        for w in (ss_tc, ss_ctrl, ss_stats):
            self._ss_section.add_widget(w)
        inner.add_widget(self._ss_section)
        # ── Make-up Study section ─────────────────────────────
        self._mu_section = BoxLayout(orientation='vertical', spacing=dp(10),
                                     size_hint_y=None, height=0, opacity=0)
        inner.add_widget(self._mu_section)
        bg_schedule('ss_display_tick', self._ss_tick, 1)
        bg_schedule('mu_display_tick', self._mu_display_tick, 1)

        self.root_box.add_widget(sv)
        self._sync()

    def _dur(self):
        if pomo_state['timer_type'] == '50/10': return (50*60, 10*60, 20*60)
        if pomo_state['timer_type'] == 'custom':
            return (pomo_state.get('custom_work_secs', 25*60),
                    pomo_state.get('custom_break_secs', 5*60), 0)
        if pomo_state['timer_type'] == 'ss':    return (0, 0, 0)
        return (25*60, 5*60, 15*60)

    def _set_type(self, t):
        if pomo_state['running'] and t != 'mu':
            return
        if makeup_state.get('running') and not makeup_state.get('paused') and t != 'mu':
            return
        pomo_state['timer_type'] = t
        self._b25.set_color(C['accent']  if t == '25/5'  else C['card3'])
        self._b50.set_color(C['accent']  if t == '50/10' else C['card3'])
        self._bss.set_color(C['cyan']    if t == 'ss'    else C['card3'])
        self._bcu.set_color(C['purple']  if t == 'custom' else C['card3'])
        self._bmu.set_color(C['purple']  if t == 'mu'    else C['card3'])

        ss_v   = (t == 'ss')
        mu_v   = (t == 'mu')
        pomo_v = not ss_v and not mu_v

        self._pomo_section.opacity = 1 if pomo_v else 0
        self._pomo_section.height  = dp(310) if pomo_v else 0
        for b in (self._sb, self._pb, self._rb):
            b.disabled = not pomo_v
            b.size_hint_y = None; b.height = dp(56) if pomo_v else 0

        self._ss_section.opacity = 1 if ss_v else 0
        self._ss_section.height  = dp(260) if ss_v else 0
        for b in (self._ss_start_btn, self._ss_pause_btn, self._ss_stop_btn):
            b.disabled = not ss_v
            b.size_hint_y = None; b.height = dp(56) if ss_v else 0

        self._mu_section.opacity = 1 if mu_v else 0
        self._mu_section.height  = dp(420) if mu_v else 0

        if mu_v:
            self._refresh_mu_section()
            return  # skip _reset()
        self._reset()

    def _show_custom_timer_dialog(self):
        body = BoxLayout(orientation='vertical', spacing=dp(12), padding=dp(22))
        _apply_bg(body, C['card'])
        body.add_widget(QLabel(text='Work duration (minutes)', size=12, color=C['text2'],
                               size_hint_y=None, height=dp(22)))
        work_ti = TextInput(text=str(int(pomo_state.get('custom_work_secs', 25*60) / 60)),
                            multiline=False, background_color=C['card3'],
                            foreground_color=C['text'], cursor_color=C['accent'],
                            font_size=sp(14), size_hint_y=None, height=dp(46),
                            padding=[dp(10), dp(10)])
        body.add_widget(work_ti)
        body.add_widget(QLabel(text='Break duration (minutes, 0 = no break)', size=12,
                               color=C['text2'], size_hint_y=None, height=dp(22)))
        break_ti = TextInput(text=str(int(pomo_state.get('custom_break_secs', 5*60) / 60)),
                              multiline=False, background_color=C['card3'],
                              foreground_color=C['text'], cursor_color=C['accent'],
                              font_size=sp(14), size_hint_y=None, height=dp(46),
                              padding=[dp(10), dp(10)])
        body.add_widget(break_ti)
        row = BoxLayout(spacing=dp(10), size_hint_y=None, height=dp(48))
        p = [None]
        cancel_btn = QBtn(text='Cancel', bg=C['card3'])
        save_btn   = QBtn(text='Save',   bg=C['accent'])
        cancel_btn.bind(on_press=lambda *_: p[0].dismiss())
        def _save(*_):
            try:
                work_mins = int(work_ti.text.strip())
                break_mins = int(break_ti.text.strip())
            except Exception:
                info_popup('Invalid Input', 'Please enter whole numbers for both durations.')
                return
            if work_mins <= 0:
                info_popup('Invalid Input', 'Timer duration must be at least 1 minute.')
                return
            if break_mins < 0:
                info_popup('Invalid Input', 'Break duration cannot be negative.')
                return
            pomo_state['custom_work_secs'] = work_mins * 60
            pomo_state['custom_break_secs'] = break_mins * 60
            self._set_type('custom')
            p[0].dismiss()
        save_btn.bind(on_press=_save)
        row.add_widget(cancel_btn); row.add_widget(save_btn)
        body.add_widget(row)
        p[0] = make_popup('Custom Timer', body, (0.78, 0.42)); p[0].open()

    def _reset(self):
        if pomo_state.get('timer_type') == 'mu':
            return
        if self._event: self._event.cancel(); self._event = None
        if (pomo_state['running'] or pomo_state['paused']) and pomo_state['is_work']:
            elapsed = pomo_state['total'] - pomo_state['remaining']
            already = pomo_state.get('_work_saved_secs', 0)
            to_save = elapsed - already
            if to_save > 0:
                _add_study_time(to_save)
        pomo_state.update(running=False, paused=False, is_work=True,
                        alert=False, alert_phase='', _work_saved_secs=0)
        # 'ss' mode: pomo section is hidden; never let remaining=0 (avoids instant _session_done)
        if pomo_state['timer_type'] == 'ss':
            pomo_state['remaining'] = 25 * 60
            pomo_state['total']     = 25 * 60
        else:
            w, _, _ = self._dur()
            pomo_state['remaining'] = w
            pomo_state['total']     = w
        pomo_state['_wall_time'] = time.time()
        self._sync()
        self._sb.text = '> Start';  self._sb.set_color(C['success'])
        self._pb.text = '|| Pause'; self._pb.set_color(C['warning'])
        self._pl.text  = 'Work Session'; self._pl.color = C['accent']
        self._prl.text = 'Work'

    def _start(self, *_):
        if pomo_state['running'] and not pomo_state['paused']: return
        pomo_state['running'] = True
        pomo_state['paused']  = False
        self._sb.text = '[ Running ]'; self._sb.set_color(C['card3'])
        pomo_state['_wall_time'] = time.time()
        self._pb.text = '|| Pause';    self._pb.set_color(C['warning'])
        if self._event: self._event.cancel()
        self._event = Clock.schedule_interval(self._tick, 1)

    def _toggle_pause(self, *_):
        if not pomo_state['running']: return
        if pomo_state['paused']:
            pomo_state['paused'] = False
            self._pb.text = '|| Pause'; self._pb.set_color(C['warning'])
            if self._event: self._event.cancel()
            pomo_state['_wall_time'] = time.time()
            self._event = Clock.schedule_interval(self._tick, 1)
        else:
            pomo_state['paused'] = True
            self._pb.text = '> Resume'; self._pb.set_color(C['success'])
            if self._event: self._event.cancel()

    def _tick(self, dt):
        if pomo_state['paused'] or not pomo_state['running']: return
        now = time.time()
        dt_real = now - pomo_state.get('_wall_time', now)
        pomo_state['_wall_time'] = now
        pomo_state['remaining'] -= dt_real
        self._sync()
        if pomo_state['remaining'] <= 0:
            self._session_done()

    def _session_done(self):
        """Called when a pomo phase timer reaches zero. No crash, no audio, no sessions."""
        if self._event: self._event.cancel(); self._event = None
        pomo_state.update(running=False, paused=False)

        w, b, _ = self._dur()

        if pomo_state['is_work']:
            # Work phase done → save any remaining unsaved time, then switch to break only when configured.
            already = pomo_state.get('_work_saved_secs', 0)
            to_save = pomo_state['total'] - already
            if to_save > 0:
                _add_study_time(to_save)
            pomo_state['_work_saved_secs'] = 0
            if b > 0:
                pomo_state.update(is_work=False, remaining=b, total=b,
                                  alert=True, alert_phase='Work Complete!')
                self._pl.text  = 'Break Time'; self._pl.color = C['success']
                self._prl.text = 'Break'
            else:
                pomo_state.update(is_work=True, remaining=0, total=w,
                                  alert=True, alert_phase='Work Complete!')
                self._pl.text  = 'Work Complete'; self._pl.color = C['success']
                self._prl.text = 'Done'
        else:
            # Break phase done → switch back to work
            pomo_state.update(is_work=True, remaining=w, total=w,
                              alert=True, alert_phase='Break Over!')
            self._pl.text  = 'Work Session'; self._pl.color = C['accent']
            self._prl.text = 'Work'

        self._sync()
        self._sb.text = '> Start';  self._sb.set_color(C['success'])
        self._pb.text = '|| Pause'; self._pb.set_color(C['warning'])

        # Navigate to screensaver which will show the flashing red alert
        global sm_ref
        if sm_ref:
            ss = sm_ref.get_screen('screensaver')
            if sm_ref.current != 'screensaver':
                ss._prev_screen = sm_ref.current
            else:
                # Already on screensaver — _prev_screen stays as-is
                pass
            sm_ref.current = 'screensaver'

    def _sync(self):
        m, s = divmod(int(pomo_state['remaining']), 60)
        self._tl.text = f'{m:02d}:{s:02d}'
        self._tl.color = (C['success'] if not pomo_state['is_work'] else
                          C['danger']  if pomo_state['remaining'] < 60 else
                          C['warning'] if pomo_state['remaining'] < 300 else C['text'])

    def on_pre_leave(self):
        """Save elapsed work time when navigating away from Pomodoro mid-session."""
        if pomo_state.get('timer_type') == 'mu':
            return
        if pomo_state['running'] and pomo_state['is_work'] and not pomo_state['paused']:
            elapsed = pomo_state['total'] - pomo_state['remaining']
            already = pomo_state.get('_work_saved_secs', 0)
            to_save = elapsed - already
            if to_save > 0:
                _add_study_time(to_save)
                pomo_state['_work_saved_secs'] = elapsed

    def on_enter_refresh(self):
        if hasattr(self, '_ss_time_lbl2'):
            self._ss_sync()
        if (pomo_state.get('timer_type') == 'mu' or makeup_state.get('active')) \
                and hasattr(self, '_mu_section') and self._mu_section.opacity > 0:
            self._refresh_mu_section()

    def _ss_tick(self, dt):
        if not study_state['running'] or study_state['paused']:
            return
        cur = study_state['elapsed'] + int(time.time() - study_state['_wall'])
        h, rem = divmod(cur, 3600); m, s = divmod(rem, 60)
        if hasattr(self, '_ss_time_lbl2'):
            self._ss_time_lbl2.text = f'{h:02d}:{m:02d}:{s:02d}' if h else f'{m:02d}:{s:02d}'

    def _ss_start(self):
        if study_state['running']: return
        study_state.update(running=True, paused=False, _wall=time.time())
        self._ss_sync()

    def _ss_pause(self):
        if not study_state['running']: return
        study_pause_toggle(); self._ss_sync()

    def _ss_stop(self):
        if not study_state['running']: return
        elapsed = study_stop_and_save(); self._ss_sync()
        if elapsed > 0:
            m, s = divmod(elapsed, 60); h, m = divmod(m, 60)
            info_popup('Session Saved', f'Studied for {f"{h}h {m}m" if h else f"{m}m {s}s"}')

    def _ss_sync(self):
        if not hasattr(self, '_ss_time_lbl2'): return
        r, p = study_state['running'], study_state['paused']
        if not r:
            self._ss_time_lbl2.text = '00:00'; self._ss_time_lbl2.color = C['cyan']
            self._ss_status_lbl2.text = 'Ready'
            self._ss_start_btn.set_color(C['success']); self._ss_start_btn.text = '> Start'
            self._ss_pause_btn.set_color(C['card3']); self._ss_stop_btn.set_color(C['card3'])
        elif p:
            self._ss_time_lbl2.color = C['warning']; self._ss_status_lbl2.text = 'Paused'
            self._ss_pause_btn.set_color(C['success']); self._ss_pause_btn.text = '> Resume'
            self._ss_start_btn.set_color(C['card3']); self._ss_stop_btn.set_color(C['danger'])
        else:
            self._ss_time_lbl2.color = C['cyan']; self._ss_status_lbl2.text = 'Studying...'
            self._ss_pause_btn.set_color(C['warning']); self._ss_pause_btn.text = '|| Pause'
            self._ss_start_btn.set_color(C['card3']); self._ss_stop_btn.set_color(C['danger'])
        tm = state.get('today_study_time', 0); th, tmm = divmod(int(tm), 60)
        self._ss_today_lbl.text = f'{th}h {tmm}m' if th else f'{tmm}m'
        wh = state.get('total_time_studied_this_week', 0) / 60
        self._ss_week_lbl.text = f'{wh:.1f}/{state.get("weekly_goal_hours", 40)}h'

    # ── Make-up Study UI ──────────────────────────────────────────────────────
    def _refresh_mu_section(self):
        self._mu_section.clear_widgets()
        if not makeup_state.get('active') or makeup_state.get('block') is None:
            self._build_mu_block_list()
        else:
            self._build_mu_timer_view()

    def _build_mu_block_list(self):
        sect = self._mu_section
        sect.add_widget(QLabel(text='Make-up Study  —  Select a Block',
                               size=14, bold=True, color=C['cyan'],
                               halign='center', size_hint_y=None, height=dp(30)))
        recs = get_today_completions()
        if not recs:
            sect.add_widget(QLabel(
                text='No study blocks configured for today.\n'
                     'Add them via study_activities in your data.',
                size=11, color=C['text3'], halign='center',
                size_hint_y=None, height=dp(50)))
            sect.height = dp(110)
            return
        sv = ScrollView(size_hint_y=None, height=dp(300))
        sg = GridLayout(cols=1, spacing=dp(8), padding=[dp(4), dp(4)], size_hint_y=None)
        sg.bind(minimum_height=sg.setter('height'))
        sv.add_widget(sg)
        for rec in sorted(recs, key=_block_sort_key):
            dur_h, dur_m = divmod(rec['duration_mins'], 60)
            dur_str = f'{dur_h}h {dur_m}m' if dur_h else f'{dur_m}m'
            done    = rec.get('completed', False)
            fill    = rec.get('filled_mins', 0)
            card = Card(color=get_color_from_hex('#052e1cff') if done else C['card2'],
                        radius=10, pad=dp(10), orientation='horizontal',
                        spacing=dp(8), size_hint_y=None, height=dp(82))
            strip = Widget(size_hint_x=None, width=dp(5))
            _rs(strip, C['success'] if done else C['cyan'])
            card.add_widget(strip)
            info = BoxLayout(orientation='vertical', spacing=dp(4))
            info.add_widget(QLabel(
                text=rec['time'], size=14, bold=True,
                color=C['success'] if done else C['text'],
                size_hint_y=None, height=dp(22)))
            if done:
                status = f'Completed  ({rec.get("method","") or ""})'
                s_color = C['text3']
            elif fill > 0:
                pct = int(fill / rec['duration_mins'] * 100)
                status = f'{fill}/{rec["duration_mins"]} min filled  ({pct}%)'
                s_color = C['cyan']
            else:
                status = f'{dur_str}  ·  {rec["routine"]}'
                s_color = C['text2']
            info.add_widget(QLabel(text=status, size=10, color=s_color,
                                   size_hint_y=None, height=dp(16)))
            if not done and fill > 0:
                pb = QBar(value=fill / rec['duration_mins'], color=C['cyan'])
                info.add_widget(pb)
            card.add_widget(info)
            if not done:
                sb = QBtn(text='Study', bg=C['cyan'], size=12,
                          h=dp(60), radius=8, size_hint_x=None, width=dp(80))
                sb.bind(on_press=lambda b, r=rec: self._on_mu_block_select(r))
                card.add_widget(sb)
            else:
                badge = Card(color=C['success2'], radius=8, pad=dp(6),
                             size_hint_x=None, width=dp(68), orientation='vertical')
                badge.add_widget(QLabel(text='Done', size=10, bold=True,
                                        color=C['text'], halign='center'))
                card.add_widget(badge)
            sg.add_widget(card)
        sect.add_widget(sv)
        sect.height = dp(350)

    def _build_mu_timer_view(self):
        sect  = self._mu_section
        block = makeup_state['block']
        if not block:
            return
        dur_h, dur_m = divmod(block['duration_mins'], 60)
        dur_str = f'{dur_h}h {dur_m}m' if dur_h else f'{dur_m}m'
        # Header
        hdr = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(8))
        back_btn = QBtn(text='< Blocks', bg=C['card3'], size=12,
                        h=dp(38), radius=8, size_hint_x=None, width=dp(92))
        back_btn.bind(on_press=lambda *_: self._mu_back_to_list())
        blk_lbl = QLabel(text=f'{block["time"]}  ·  {dur_str}  ·  {block["routine"]}',
                         size=12, bold=True, color=C['cyan'], valign='middle')
        hdr.add_widget(back_btn); hdr.add_widget(blk_lbl)
        sect.add_widget(hdr)
        # Timer card
        tc = Card(color=C['card'], radius=16, pad=dp(14),
                  orientation='vertical', spacing=dp(8),
                  size_hint_y=None, height=dp(140))
        rem = makeup_state['remaining_secs']
        h2, r2 = divmod(rem, 3600); m2, s2 = divmod(r2, 60)
        t_txt = f'{h2:02d}:{m2:02d}:{s2:02d}' if h2 else f'{m2:02d}:{s2:02d}'
        self._mu_time_display = QLabel(
            text=t_txt, size=52, bold=True, color=C['cyan'],
            halign='center', size_hint_y=None, height=dp(70))
        total = makeup_state['total_secs']
        prg   = (total - rem) / total if total > 0 else 0.0
        self._mu_prog_bar = QBar(value=prg, color=C['cyan'])
        self._mu_status_display = QLabel(
            text='Tap Start to begin', size=10, color=C['text3'],
            halign='center', size_hint_y=None, height=dp(18))
        tc.add_widget(self._mu_time_display)
        tc.add_widget(self._mu_prog_bar)
        tc.add_widget(self._mu_status_display)
        sect.add_widget(tc)
        # Controls
        ctrl = BoxLayout(size_hint_y=None, height=dp(54), spacing=dp(10))
        run_v, pau_v = makeup_state['running'], makeup_state['paused']
        s_lbl = ('||  Pause' if (run_v and not pau_v) else
                 ('>  Resume' if (run_v and pau_v) else '>  Start'))
        s_col = C['warning'] if (run_v and not pau_v) else C['success']
        self._mu_start_disp_btn = QBtn(text=s_lbl, bg=s_col, size=14, radius=12)
        stop_btn = QBtn(text='Stop', bg=C['danger'], size=14, radius=12)
        def _toggle_mu(*_):
            if makeup_state['running']:
                makeup_pause_toggle()
            else:
                makeup_start()
            self._mu_sync_display()
        self._mu_start_disp_btn.bind(on_press=_toggle_mu)
        stop_btn.bind(on_press=lambda *_: self._mu_back_to_list())
        ctrl.add_widget(self._mu_start_disp_btn); ctrl.add_widget(stop_btn)
        sect.add_widget(ctrl)
        # Fullscreen button
        fs_btn = QBtn(text='Go to Fullscreen Timer', bg=C['card2'],
                      size=12, h=dp(42), radius=8)
        fs_btn.bind(on_press=lambda *_: self._mu_go_screensaver())
        sect.add_widget(fs_btn)
        sect.add_widget(QLabel(
            text='Timer keeps running in screensaver',
            size=9, color=C['text3'], halign='center',
            size_hint_y=None, height=dp(16)))
        sect.height = dp(370)
        self._mu_sync_display()

    def _mu_sync_display(self):
        if not hasattr(self, '_mu_time_display'):
            return
        rem = makeup_state['remaining_secs']
        h2, r2 = divmod(rem, 3600); m2, s2 = divmod(r2, 60)
        self._mu_time_display.text = (f'{h2:02d}:{m2:02d}:{s2:02d}' if h2
                                      else f'{m2:02d}:{s2:02d}')
        total = makeup_state['total_secs']
        if hasattr(self, '_mu_prog_bar'):
            self._mu_prog_bar.set_value((total - rem) / total if total > 0 else 0.0)
        run_v, pau_v = makeup_state['running'], makeup_state['paused']
        if hasattr(self, '_mu_status_display'):
            if makeup_state.get('completed'):
                self._mu_status_display.text  = 'Block Complete!'
                self._mu_status_display.color = C['success']
            elif not run_v:
                self._mu_status_display.text  = 'Tap Start to begin'
                self._mu_status_display.color = C['text3']
            elif pau_v:
                self._mu_status_display.text  = 'Paused'
                self._mu_status_display.color = C['warning']
            else:
                self._mu_status_display.text  = 'Studying...'
                self._mu_status_display.color = C['success']
        if hasattr(self, '_mu_start_disp_btn'):
            if run_v and not pau_v:
                self._mu_start_disp_btn.text = '||  Pause'
                self._mu_start_disp_btn.set_color(C['warning'])
            elif run_v and pau_v:
                self._mu_start_disp_btn.text = '>  Resume'
                self._mu_start_disp_btn.set_color(C['success'])
            else:
                self._mu_start_disp_btn.text = '>  Start'
                self._mu_start_disp_btn.set_color(C['success'])

    def _mu_display_tick(self, dt):
        if not makeup_state.get('active') or not makeup_state.get('running') \
                or makeup_state.get('paused'):
            return
        self._mu_sync_display()

    def _on_mu_block_select(self, rec):
        filled = rec.get('filled_mins', 0)
        remaining_needed = max(1, rec['duration_mins'] - filled)
        total_secs = remaining_needed * 60
        makeup_state.update(active=True, block=rec, total_secs=total_secs,
                            remaining_secs=total_secs, running=False, paused=True,
                            completed=False, _saved_secs=0)
        self._refresh_mu_section()

    def _mu_back_to_list(self):
        if makeup_state.get('running') and not makeup_state.get('paused'):
            choice_popup('Stop Timer?',
                         'Save partial study time and return to block list?',
                         'Stop & Save', 'Cancel',
                         on_yes=self._mu_do_back, danger=False)
        else:
            self._mu_do_back()

    def _mu_do_back(self):
        if _mu_clock_ev[0]:
            try: _mu_clock_ev[0].cancel()
            except: pass
            _mu_clock_ev[0] = None
        _mu_save_partial()
        makeup_state.update(active=False, block=None, running=False, paused=True,
                            remaining_secs=0, total_secs=0, _saved_secs=0, completed=False)
        self._refresh_mu_section()

    def _mu_go_screensaver(self):
        global sm_ref
        if sm_ref:
            ss = sm_ref.get_screen('screensaver')
            ss._prev_screen = 'pomodoro'
            sm_ref.current  = 'screensaver'    

# ═══════════════════════════════════════════════════════════
# EXAMS SCREEN
# ═══════════════════════════════════════════════════════════
class ExamsScreen(Screen):
    def __init__(self, **kw):
        super().__init__(name='exams', **kw)
        self.root_box = BoxLayout(orientation='vertical')
        _apply_bg(self.root_box, C['bg'])
        self.add_widget(self.root_box)

    def on_enter_refresh(self):
        self.root_box.clear_widgets()
        hdr = BoxLayout(orientation='horizontal', size_hint_y=None, height=dp(58),
                        padding=[dp(14), dp(10)])
        _apply_bg(hdr, C['card2'])
        hdr.add_widget(QLabel(text='Exam To-Do List', size=17, bold=True, color=C['warning']))
        self.root_box.add_widget(hdr)

        sv = ScrollView()
        grid = GridLayout(cols=1, spacing=dp(12), padding=[dp(10), dp(10)], size_hint_y=None)
        grid.bind(minimum_height=grid.setter('height'))
        sv.add_widget(grid)

        today = datetime.now().date()
        exams = sorted(state['exams'],
                       key=lambda e: datetime.strptime(e['date'], '%Y-%m-%d').date()
                       if e.get('date') else datetime.max.date())
        future_exams = exams  # Load all undeleted exams

        if not future_exams:
            ec = Card(color=C['card'], size_hint_y=None, height=dp(110), orientation='vertical')
            ec.add_widget(QLabel(text='No upcoming exams.',
                                 size=14, color=C['text2'], halign='center'))
            grid.add_widget(ec)
        else:
            for exam in future_exams:
                self._exam_card(grid, exam, today)
        self.root_box.add_widget(sv)

    def _exam_card(self, parent, exam, today):
        try:
            du = (datetime.strptime(exam['date'], '%Y-%m-%d').date() - today).days
        except:
            du = 999
        accent  = exam_urgency_color(du)
        day_txt = ('TODAY!' if du == 0 else 'Tomorrow' if du == 1
                   else f'{abs(du)}d ago' if du < 0 else f'In {du}d')
        eid   = exam.get('id', '')
        todos = state.setdefault('exam_todos', {}).get(eid, [])

        card = Card(color=C['card'], radius=14, pad=dp(12),
                    orientation='vertical', spacing=dp(6), size_hint_y=None, height=dp(10))

        hr = BoxLayout(orientation='horizontal', size_hint_y=None, height=dp(34))
        badge = Widget(size_hint_x=None, width=dp(6)); _apply_bg(badge, accent)
        hr.add_widget(badge); hr.add_widget(Sp(size_hint_x=None, width=dp(8)))
        hi = BoxLayout(orientation='vertical')
        hi.add_widget(QLabel(text=exam['name'], size=14, bold=True, size_hint_y=None, height=dp(22)))
        done = sum(1 for t in todos if t.get('completed', False))
        hi.add_widget(QLabel(text=f'{exam["date"]}  ·  {day_txt}  ·  {done}/{len(todos)} done',
                             size=9, color=accent, size_hint_y=None, height=dp(14)))
        hr.add_widget(hi)
        card.add_widget(hr)
        card.add_widget(Divider())

        todo_col = BoxLayout(orientation='vertical', spacing=dp(4), size_hint_y=None, height=dp(0))
        todo_col.bind(minimum_height=todo_col.setter('height'))

        def _ask_all_done():
            def _do_delete():
                state['exams'] = [ex for ex in state['exams']
                                  if ex.get('id') != eid]
                state['exam_todos'].pop(eid, None)
                save_data(["structure"])
                self.on_enter_refresh()
            choice_popup(
                'All Tasks Complete!',
                f'Every to-do for "{exam["name"]}" is done.\n'
                'Delete this exam from the list?',
                yes_text='Delete Exam', no_text='Keep It',
                on_yes=_do_delete, on_no=_refresh, danger=True)

        def _refresh(ec=card, tc=todo_col, eid2=eid):
            tc.clear_widgets()
            tds = state.setdefault('exam_todos', {}).get(eid2, [])
            for i, t in enumerate(tds):
                row = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(6))
                is_done = t.get('completed', False)
                chk = QBtn(text='v' if is_done else ' ',
                           bg=C['success'] if is_done else C['card3'],
                           size=13, h=dp(38), radius=8, size_hint_x=None, width=dp(40))
                def _tog(b, idx=i, e=eid2):
                    td2 = state.setdefault('exam_todos', {}).get(e, [])
                    if idx < len(td2):
                        td2[idx]['completed'] = not td2[idx].get('completed', False)
                        save_data(["todos"])
                        if td2 and all(t.get('completed', False) for t in td2):
                            _ask_all_done()
                        else:
                            _refresh()
                chk.bind(on_press=_tog)
                lbl = QLabel(text=t['task'], size=12, color=C['text3'] if is_done else C['text'])
                db  = QBtn(text='X', bg=C['danger'], size=11, h=dp(38), radius=8,
                           size_hint_x=None, width=dp(38))
                def _del(b, idx=i, e=eid2):
                    td3 = state.setdefault('exam_todos', {}).get(e, [])
                    if idx < len(td3):
                        td3.pop(idx); save_data(["todos"]); _refresh()
                db.bind(on_press=_del)
                row.add_widget(chk); row.add_widget(lbl); row.add_widget(db)
                tc.add_widget(row)
            add_r = BoxLayout(size_hint_y=None, height=dp(40), spacing=dp(6))
            ti = TextInput(hint_text='New task...', multiline=False,
                           background_color=C['card3'], foreground_color=C['text'],
                           cursor_color=C['accent'], font_size=sp(12), padding=[dp(8), dp(8)])
            def _add(*_, e=eid2):
                v = ti.text.strip()
                if v:
                    state.setdefault('exam_todos', {}).setdefault(e, []).append(
                        {'task': v, 'completed': False})
                    save_data(["todos"]); ti.text = ''; _refresh()
            ab = QBtn(text='+', bg=C['success'], size=14, h=dp(36), radius=8,
                      size_hint_x=None, width=dp(40))
            ab.bind(on_press=_add); ti.bind(on_text_validate=_add)
            add_r.add_widget(ti); add_r.add_widget(ab)
            tc.add_widget(add_r)
            n = len(state.setdefault('exam_todos', {}).get(eid2, []))
            ec.height = dp(34 + 8 + 4 + (n + 1) * 46 + 16)

        card.add_widget(todo_col)
        _refresh()
        parent.add_widget(card)


    def on_pre_enter(self): self.on_enter_refresh()

# ═══════════════════════════════════════════════════════════
# ACTIVITY SETS SCREEN
# ═══════════════════════════════════════════════════════════
class ActivitySetsScreen(Screen):
    def __init__(self, **kw):
        super().__init__(name='activity_sets', **kw)
        self.view     = 'sets'
        self.root_box = BoxLayout(orientation='vertical')
        _apply_bg(self.root_box, C['bg'])
        self.add_widget(self.root_box)

    def on_enter_refresh(self):
        self.root_box.clear_widgets()
        hdr = BoxLayout(orientation='horizontal', size_hint_y=None, height=dp(58),
                        padding=[dp(10), dp(8)], spacing=dp(8))
        _apply_bg(hdr, C['card2'])
        tb1 = QBtn(text='Sets',       bg=C['accent'] if self.view=='sets'      else C['card3'],
                   size=12, h=dp(40), radius=8, size_hint_x=None, width=dp(100))
        tb2 = QBtn(text='Super Sets', bg=C['purple'] if self.view=='supersets' else C['card3'],
                   size=12, h=dp(40), radius=8, size_hint_x=None, width=dp(120))
        tb1.bind(on_press=lambda *_: self._sw('sets'))
        tb2.bind(on_press=lambda *_: self._sw('supersets'))
        hdr.add_widget(tb1); hdr.add_widget(tb2); hdr.add_widget(Sp())
        ab = QBtn(text='+ Add', bg=C['accent'] if self.view=='sets' else C['purple'],
                  size_hint_x=None, width=dp(80), size=12)
        ab.bind(on_press=lambda *_: self._add_set() if self.view=='sets' else self._add_super())
        hdr.add_widget(ab); self.root_box.add_widget(hdr)
        sv   = ScrollView()
        grid = GridLayout(cols=1, spacing=dp(8), padding=[dp(10), dp(10)], size_hint_y=None)
        grid.bind(minimum_height=grid.setter('height')); sv.add_widget(grid)
        (self._build_sets if self.view == 'sets' else self._build_supers)(grid)
        self.root_box.add_widget(sv)

    def _sw(self, v): self.view = v; self.on_enter_refresh()

    def _build_sets(self, p):
        if not state['activity_sets']:
            e = Card(color=C['card'], size_hint_y=None, height=dp(100), orientation='vertical')
            e.add_widget(QLabel(text='No activity sets yet.', size=14,
                                color=C['text2'], halign='center'))
            p.add_widget(e); return
        for sn, sd in state['activity_sets'].items():
            acts = sd.get('activities',[]); used = len(state['set_used_activities'].get(sn,[]))
            card = Card(color=C['card'], radius=14, pad=dp(14),
                        orientation='horizontal', spacing=dp(10),
                        size_hint_y=None, height=dp(100))
            info = BoxLayout(orientation='vertical', spacing=dp(4))
            info.add_widget(QLabel(text=sn, size=15, bold=True, color=C['accent']))
            info.add_widget(QLabel(
                text=f'{len(acts)} activities  -  {used}/{len(acts)} used',
                size=11, color=C['text2']))
            info.add_widget(QLabel(
                text=', '.join(acts[:3]) + ('...' if len(acts)>3 else ''),
                size=10, color=C['text3']))
            card.add_widget(info)
            btns = BoxLayout(orientation='horizontal', spacing=dp(6),
                             size_hint_x=None, width=dp(220))
            eb = QBtn(text='Edit',   bg=C['accent'], size=11, radius=8)
            rb = QBtn(text='Reset',  bg=C['warning'], size=11, radius=8)
            db = QBtn(text='Delete', bg=C['danger'],  size=11, radius=8)
            eb.bind(on_press=lambda *_, n=sn: self._add_set(n))
            rb.bind(on_press=lambda *_, n=sn: self._reset_set(n))
            db.bind(on_press=lambda *_, n=sn: confirm_popup(
                'Delete Set', f'Delete "{n}"?', lambda: self._del_set(n)))
            btns.add_widget(eb); btns.add_widget(rb); btns.add_widget(db)
            card.add_widget(btns); p.add_widget(card)

    def _build_supers(self, p):
        if not state['super_sets']:
            e = Card(color=C['card'], size_hint_y=None, height=dp(100), orientation='vertical')
            e.add_widget(QLabel(text='No super sets yet.', size=14,
                                color=C['text2'], halign='center'))
            p.add_widget(e); return
        for sn, sd in state['super_sets'].items():
            sel = sd.get('selected_sets',[])
            card = Card(color=get_color_from_hex('#130a22ff'), radius=14, pad=dp(14),
                        orientation='horizontal', spacing=dp(10),
                        size_hint_y=None, height=dp(100))
            info = BoxLayout(orientation='vertical', spacing=dp(4))
            info.add_widget(QLabel(text=f'[SS]  {sn}', size=15, bold=True, color=C['purple']))
            info.add_widget(QLabel(text=f'{len(sel)} sets included', size=11, color=C['text2']))
            info.add_widget(QLabel(
                text=', '.join(sel[:3]) + ('...' if len(sel)>3 else ''),
                size=10, color=C['text3']))
            card.add_widget(info)
            btns = BoxLayout(orientation='horizontal', spacing=dp(6),
                             size_hint_x=None, width=dp(150))
            eb = QBtn(text='Edit',   bg=C['purple'], size=11, radius=8)
            db = QBtn(text='Delete', bg=C['danger'],  size=11, radius=8)
            eb.bind(on_press=lambda *_, n=sn: self._add_super(n))
            db.bind(on_press=lambda *_, n=sn: confirm_popup(
                'Delete', f'Delete "{n}"?', lambda: self._del_super(n)))
            btns.add_widget(eb); btns.add_widget(db); card.add_widget(btns)
            p.add_widget(card)

    def _add_set(self, sn=None):
        is_e = sn is not None
        al   = list(state['activity_sets'].get(sn,{}).get('activities',[]))
        body = BoxLayout(orientation='vertical', spacing=dp(10), padding=dp(20))
        _apply_bg(body, C['card'])
        if not is_e:
            body.add_widget(QLabel(text='Set Name', size=12, color=C['text2'],
                                   size_hint_y=None, height=dp(22)))
            nt = TextInput(hint_text='e.g. Flash Cards...', multiline=False,
                           background_color=C['card3'], foreground_color=C['text'],
                           cursor_color=C['accent'], font_size=sp(14),
                           size_hint_y=None, height=dp(44), padding=[dp(10),dp(10)])
            body.add_widget(nt)
        body.add_widget(QLabel(text='Activities (min. 2)', size=12, color=C['text2'],
                               size_hint_y=None, height=dp(22)))
        sv = ScrollView(size_hint_y=None, height=dp(110))
        ag = GridLayout(cols=1, size_hint_y=None, spacing=dp(4))
        ag.bind(minimum_height=ag.setter('height')); sv.add_widget(ag)
        def _ref():
            ag.clear_widgets()
            for a in al:
                row = BoxLayout(size_hint_y=None, height=dp(36), spacing=dp(6))
                row.add_widget(QLabel(text=a, size=12, color=C['text']))
                rb = QBtn(text='X', bg=C['danger'], size=13, h=dp(32), radius=6,
                          size_hint_x=None, width=dp(40))
                rb.bind(on_press=lambda b, av=a: [al.remove(av), _ref()])
                row.add_widget(rb); ag.add_widget(row)
        _ref(); body.add_widget(sv)
        ar = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        at = TextInput(hint_text='Add activity...', multiline=False,
                       background_color=C['card3'], foreground_color=C['text'],
                       cursor_color=C['accent'], font_size=sp(13), padding=[dp(10),dp(10)])
        def _add(*_):
            v = at.text.strip()
            if v and v not in al: al.append(v); at.text = ''; _ref()
        aa = QBtn(text='Add', bg=C['success'], size=13, h=dp(40), radius=8,
                  size_hint_x=None, width=dp(70))
        aa.bind(on_press=_add); at.bind(on_text_validate=_add)
        ar.add_widget(at); ar.add_widget(aa); body.add_widget(ar)
        p = [None]; brow = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(10))
        cb = QBtn(text='Cancel', bg=C['card3']); sb = QBtn(text='Save', bg=C['success'])
        def _save(*_):
            if len(al) < 2: return
            if is_e:
                state['activity_sets'][sn]['activities'] = al[:]
            else:
                n = nt.text.strip()
                if not n or n in state['activity_sets']: return
                state['activity_sets'][n] = {'activities': al[:]}
                state['set_used_activities'][n] = []
            save_data(["structure"]); p[0].dismiss(); self.on_enter_refresh()
        cb.bind(on_press=lambda *_: p[0].dismiss()); sb.bind(on_press=_save)
        brow.add_widget(cb); brow.add_widget(sb); body.add_widget(brow)
        p[0] = make_popup(f'Edit Set: {sn}' if is_e else 'Create Activity Set',
                          body, (0.85, 0.88)); p[0].open()

    def _reset_set(self, n):
        state['set_used_activities'][n] = []; save_data(["structure"]); self.on_enter_refresh()

    def _del_set(self, n):
        state['activity_sets'].pop(n,None); state['set_used_activities'].pop(n,None)
        for ss in state['super_sets'].values():
            ss['selected_sets'] = [s for s in ss.get('selected_sets',[]) if s != n]
        save_data(["structure"]); self.on_enter_refresh()

    def _add_super(self, ssn=None):
        is_e = ssn is not None
        sel  = set(state['super_sets'].get(ssn,{}).get('selected_sets',[]))
        if not state['activity_sets']: return
        body = BoxLayout(orientation='vertical', spacing=dp(10), padding=dp(20))
        _apply_bg(body, C['card'])
        if not is_e:
            body.add_widget(QLabel(text='Super Set Name', size=12, color=C['text2'],
                                   size_hint_y=None, height=dp(22)))
            nt = TextInput(hint_text='e.g. Full Body Workout...', multiline=False,
                           background_color=C['card3'], foreground_color=C['text'],
                           cursor_color=C['accent'], font_size=sp(14),
                           size_hint_y=None, height=dp(44), padding=[dp(10),dp(10)])
            body.add_widget(nt)
        body.add_widget(QLabel(text='Select Activity Sets (min. 2)', size=12,
                               color=C['text2'], size_hint_y=None, height=dp(22)))
        sv = ScrollView(size_hint_y=None, height=dp(160))
        sg = GridLayout(cols=1, size_hint_y=None, spacing=dp(4))
        sg.bind(minimum_height=sg.setter('height')); sv.add_widget(sg)
        p = [None]
        def _ref():
            sg.clear_widgets()
            for sn in state['activity_sets']:
                is_s = sn in sel
                b = QBtn(text=f'{"[v]" if is_s else "[ ]"}  {sn}',
                         bg=C['success'] if is_s else C['card3'], size=13, h=dp(40), radius=8)
                def _tog(btn, n=sn):
                    sel.discard(n) if n in sel else sel.add(n); _ref()
                b.bind(on_press=_tog); sg.add_widget(b)
        _ref(); body.add_widget(sv)
        brow = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(10))
        cb = QBtn(text='Cancel', bg=C['card3']); sb = QBtn(text='Save', bg=C['success'])
        def _save(*_):
            if len(sel) < 2: return
            if is_e:
                state['super_sets'][ssn]['selected_sets'] = list(sel)
            else:
                n = nt.text.strip()
                if not n or n in state['super_sets']: return
                state['super_sets'][n] = {'selected_sets': list(sel),
                                          'sets': list(state['activity_sets'].keys())}
            save_data(["structure"]); p[0].dismiss(); self.on_enter_refresh()
        cb.bind(on_press=lambda *_: p[0].dismiss()); sb.bind(on_press=_save)
        brow.add_widget(cb); brow.add_widget(sb); body.add_widget(brow)
        p[0] = make_popup(f'Edit Super Set: {ssn}' if is_e else 'Create Super Set',
                          body, (0.85, 0.88)); p[0].open()

    def _del_super(self, n):
        state['super_sets'].pop(n,None); save_data(["structure"]); self.on_enter_refresh()

    def on_pre_enter(self): self.on_enter_refresh()

# ═══════════════════════════════════════════════════════════
# SPACED REPETITION SCREEN
# ═══════════════════════════════════════════════════════════
class SpacedRepetitionScreen(Screen):
    BOX_COLORS = None

    def __init__(self, **kw):
        super().__init__(name='spaced_rep', **kw)
        SpacedRepetitionScreen.BOX_COLORS = [
            C['danger'], C['warning'], C['accent'], C['purple'], C['success']]
        self.root_box = BoxLayout(orientation='vertical')
        _apply_bg(self.root_box, C['bg'])
        self.add_widget(self.root_box)

    def on_enter_refresh(self):
        self.root_box.clear_widgets()
        due = sr_get_due_items()

        hdr = BoxLayout(orientation='horizontal', size_hint_y=None, height=dp(58),
                        padding=[dp(14), dp(10)], spacing=dp(10))
        _apply_bg(hdr, C['card2'])
        hdr.add_widget(QLabel(text='Spaced Repetition', size=17, bold=True))
        if due:
            rb = QBtn(text=f'Review  ({len(due)} due)', bg=C['warning'],
                     size_hint_x=None, width=dp(160), size=12)
            rb.bind(on_press=lambda *_: self._start_review(due))
            hdr.add_widget(rb)
        ab = QBtn(text='+ Add', bg=C['accent'], size_hint_x=None, width=dp(72), size=12)
        ab.bind(on_press=lambda *_: self._add_dialog())
        hdr.add_widget(ab)
        self.root_box.add_widget(hdr)

        sv   = ScrollView()
        grid = GridLayout(cols=1, spacing=dp(8), padding=[dp(10), dp(10)], size_hint_y=None)
        grid.bind(minimum_height=grid.setter('height'))
        sv.add_widget(grid)

        BOX_LABELS = ['Every day', 'Every 2 days', 'Every 4 days',
                      'Every 9 days', 'Every 14 days']
        today_str  = datetime.now().date().strftime('%Y-%m-%d')

        for i in range(5):
            bn       = i + 1
            items    = [it for it in state['sr_items'] if it['box'] == bn]
            due_here = [it for it in items if it.get('next_review','9999') <= today_str]
            color    = self.BOX_COLORS[i]

            card = Card(color=C['card'], radius=14, pad=dp(14),
                       orientation='vertical', spacing=dp(6),
                       size_hint_y=None, height=dp(128))

            tr = BoxLayout(orientation='horizontal', size_hint_y=None, height=dp(28))
            tr.add_widget(QLabel(text=f'Box {bn}  -  {BOX_LABELS[i]}',
                                size=14, bold=True, color=color))
            tr.add_widget(QLabel(text=f'{len(items)} items',
                                size=11, color=C['text2'], halign='right'))
            card.add_widget(tr)

            if due_here:
                card.add_widget(QLabel(
                    text=f'>> {len(due_here)} due for review',
                    size=11, color=C['warning'], size_hint_y=None, height=dp(18)))

            preview = '   '.join(
                f'{it["subject"]}: {it["topic"][:18]}' for it in items[:2])
            if len(items) > 2:
                preview += f'   (+{len(items)-2})'
            card.add_widget(QLabel(text=preview or 'Empty',
                                  size=10, color=C['text3']))

            br = BoxLayout(orientation='horizontal', size_hint_y=None, height=dp(36))
            br.add_widget(Sp())
            vb = QBtn(text='View', bg=color, size=11, h=dp(34), radius=8,
                     size_hint_x=None, width=dp(90))
            vb.bind(on_press=lambda *_, b=bn: self._view_box(b))
            br.add_widget(vb)
            card.add_widget(br)
            grid.add_widget(card)

        self.root_box.add_widget(sv)

    def _add_dialog(self):
        body = BoxLayout(orientation='vertical', spacing=dp(12), padding=dp(20))
        _apply_bg(body, C['card'])
        body.add_widget(QLabel(text='Subject', size=12, color=C['text2'],
                              size_hint_y=None, height=dp(22)))
        st = TextInput(hint_text='e.g. Physics', multiline=False,
                      background_color=C['card3'], foreground_color=C['text'],
                      cursor_color=C['accent'], font_size=sp(14),
                      size_hint_y=None, height=dp(44), padding=[dp(10),dp(10)])
        body.add_widget(st)
        body.add_widget(QLabel(text='Topic', size=12, color=C['text2'],
                              size_hint_y=None, height=dp(22)))
        tt = TextInput(hint_text="e.g. Newton's 3rd law", multiline=False,
                      background_color=C['card3'], foreground_color=C['text'],
                      cursor_color=C['accent'], font_size=sp(14),
                      size_hint_y=None, height=dp(44), padding=[dp(10),dp(10)])
        body.add_widget(tt)
        p = [None]
        brow = BoxLayout(spacing=dp(10), size_hint_y=None, height=dp(48))
        cb = QBtn(text='Cancel', bg=C['card3'])
        ab = QBtn(text='Add to Box 1', bg=C['success'])
        def _save(*_):
            s = st.text.strip(); t = tt.text.strip()
            if s and t:
                sr_add_item(s, t)
                p[0].dismiss()
                self.on_enter_refresh()
        cb.bind(on_press=lambda *_: p[0].dismiss()); ab.bind(on_press=_save)
        brow.add_widget(cb); brow.add_widget(ab); body.add_widget(brow)
        p[0] = make_popup('Add SR Item', body, (0.82, 0.62)); p[0].open()

    def _view_box(self, box_num):
        BOX_LABELS = ['Every day','Every 2 days','Every 4 days','Every 9 days','Every 14 days']
        color     = self.BOX_COLORS[box_num - 1]
        today_str = datetime.now().date().strftime('%Y-%m-%d')

        body = BoxLayout(orientation='vertical', spacing=dp(10), padding=dp(16))
        _apply_bg(body, C['card'])
        body.add_widget(QLabel(
            text=f'Box {box_num}  -  {BOX_LABELS[box_num-1]}',
            size=15, bold=True, color=color, size_hint_y=None, height=dp(30)))

        sv = ScrollView()
        sg = GridLayout(cols=1, size_hint_y=None, spacing=dp(4))
        sg.bind(minimum_height=sg.setter('height'))
        sv.add_widget(sg)

        def _refresh():
            sg.clear_widgets()
            cur = [it for it in state['sr_items'] if it['box'] == box_num]
            if not cur:
                sg.add_widget(QLabel(text='No items in this box.',
                                    size=13, color=C['text2'],
                                    size_hint_y=None, height=dp(50)))
                return
            for it in cur:
                row = BoxLayout(orientation='horizontal', size_hint_y=None, height=dp(66),
                               padding=[dp(8),dp(6)], spacing=dp(8))
                _apply_bg(row, C['card2'], 8)
                info = BoxLayout(orientation='vertical', spacing=dp(2))
                is_due = it.get('next_review','9999') <= today_str
                info.add_widget(QLabel(text=f'{it["subject"]}: {it["topic"]}',
                                      size=13, bold=True))
                info.add_widget(QLabel(
                    text='Due now!' if is_due else f'Next: {it.get("next_review","?")}',
                    size=10, color=C['warning'] if is_due else C['text2']))
                row.add_widget(info)
                db = QBtn(text='X', bg=C['danger'], size=13, h=dp(44), radius=8,
                         size_hint_x=None, width=dp(44))
                def _del(b, iid=it['id']):
                    sr_delete_item(iid); _refresh()
                db.bind(on_press=_del); row.add_widget(db)
                sg.add_widget(row)

        _refresh(); body.add_widget(sv)
        p = [None]
        cb = QBtn(text='Close', bg=C['card3'], size_hint_y=None, height=dp(46))
        cb.bind(on_press=lambda *_: p[0].dismiss()); body.add_widget(cb)
        p[0] = make_popup(f'Box {box_num}', body, (0.88, 0.82)); p[0].open()

    def _start_review(self, due_items):
        if not due_items:
            info_popup('All Done!', 'Nothing due for review today!'); return

        BOX_LABELS = ['Every day', 'Every 2 days', 'Every 4 days',
                      'Every 9 days', 'Every 14 days']

        initial_due_ids  = {it['id'] for it in due_items}
        reviewed_ids     = set()
        session_complete = [False]

        rs = {'items': list(due_items), 'idx': 0, 'correct': 0, 'wrong': 0}
        p  = [None]

        body = BoxLayout(orientation='vertical', spacing=dp(12), padding=dp(22))
        _apply_bg(body, C['card'])

        prog_lbl = QLabel(text='', size=11, color=C['text2'],
                          halign='right', size_hint_y=None, height=dp(22))
        box_lbl  = QLabel(text='', size=12, bold=True,
                          size_hint_y=None, height=dp(22))

        item_card = Card(color=C['card2'], radius=12, pad=dp(18),
                         orientation='vertical', spacing=dp(8),
                         size_hint_y=None, height=dp(134))
        subj_lbl  = QLabel(text='', size=12, color=C['text2'],
                           halign='center', size_hint_y=None, height=dp(22))
        topic_lbl = QLabel(text='', size=19, bold=True, halign='center',
                           valign='middle')
        item_card.add_widget(subj_lbl)
        item_card.add_widget(topic_lbl)

        hint = QLabel(text='Did you recall this correctly?',
                      size=11, color=C['text2'], halign='center',
                      size_hint_y=None, height=dp(26))

        skip_lbl = QLabel(
            text='Closing without finishing will move remaining due\n'
                 'items back one box automatically.',
            size=9, color=C['text3'], halign='center',
            size_hint_y=None, height=dp(30))

        btn_row  = BoxLayout(size_hint_y=None, height=dp(58), spacing=dp(14))
        miss_btn = QBtn(text='X   Missed', bg=C['danger'],  size=15)
        got_btn  = QBtn(text='v   Got It', bg=C['success'], size=15)
        btn_row.add_widget(miss_btn)
        btn_row.add_widget(got_btn)

        for w in (prog_lbl, box_lbl, item_card, hint, btn_row, skip_lbl):
            body.add_widget(w)

        def _load():
            it  = rs['items'][rs['idx']]
            box = it['box']
            prog_lbl.text  = f'{rs["idx"] + 1} / {len(rs["items"])}'
            box_lbl.text   = f'Box {box}  -  {BOX_LABELS[box - 1]}'
            box_lbl.color  = self.BOX_COLORS[box - 1]
            subj_lbl.text  = it['subject']
            topic_lbl.text = it['topic']

        def _answer(success):
            item_id = rs['items'][rs['idx']]['id']
            reviewed_ids.add(item_id)
            sr_review_item(item_id, success)
            if success: rs['correct'] += 1
            else:       rs['wrong']   += 1
            rs['idx'] += 1
            if rs['idx'] >= len(rs['items']):
                _summary()
            else:
                _load()

        def _summary():
            session_complete[0] = True
            p[0].dismiss()
            total = rs['correct'] + rs['wrong']
            pct   = int(rs['correct'] / total * 100) if total else 0
            info_popup('Review Complete!',
                       f'Score: {rs["correct"]}/{total}  ({pct}%)\n'
                       f'Correct: {rs["correct"]}   Missed: {rs["wrong"]}')

        def _on_dismiss(popup_instance):
            if not session_complete[0]:
                today_str  = datetime.now().date().strftime('%Y-%m-%d')
                unreviewed = [
                    it for it in state['sr_items']
                    if it['id'] in initial_due_ids
                    and it['id'] not in reviewed_ids
                ]
                if unreviewed:
                    for item in unreviewed:
                        item['box']         = max(1, item['box'] - 1)
                        item['next_review'] = today_str
                    _save_sr_file(state['sr_items'])
            self.on_enter_refresh()

        got_btn.bind(on_press=lambda *_: _answer(True))
        miss_btn.bind(on_press=lambda *_: _answer(False))

        p[0] = make_popup('Review Session', body, (0.88, 0.80))
        p[0].bind(on_dismiss=_on_dismiss)
        p[0].open()
        _load()

    def on_pre_enter(self): self.on_enter_refresh()

# ═══════════════════════════════════════════════════════════
# CURRENT BLOCK SCREEN (Time-Block Tasks)
# ═══════════════════════════════════════════════════════════
class CurrentBlockScreen(Screen):
    def __init__(self, **kw):
        super().__init__(name='current_block', **kw)
        self.root_box = BoxLayout(orientation='vertical')
        _apply_bg(self.root_box, C['bg'])
        self.add_widget(self.root_box)

    def on_enter_refresh(self):
        self.root_box.clear_widgets()
        hdr = BoxLayout(orientation='horizontal', size_hint_y=None, height=dp(58), padding=[dp(14), dp(10)])
        _apply_bg(hdr, C['card2'])
        bb = QBtn(text='< Home', bg=C['card3'], size_hint_x=None, width=dp(80), size=12)
        bb.bind(on_press=lambda *_: setattr(sm_ref, 'current', 'home'))
        hdr.add_widget(bb)
        
        block = get_current_tb_block()
        if not block:
            hdr.add_widget(QLabel(text='  No Active Time-Block', size=16, bold=True))
            self.root_box.add_widget(hdr)
            return
        
        hdr.add_widget(QLabel(text=f'  Block: {block.get("name", "Unknown")}', size=16, bold=True))
        self.root_box.add_widget(hdr)

        sv = ScrollView()
        grid = GridLayout(cols=1, spacing=dp(8), padding=[dp(10), dp(10)], size_hint_y=None)
        grid.bind(minimum_height=grid.setter('height'))
        sv.add_widget(grid)

        for act in block.get('activities', []):
            is_anchor = act.get('is_anchor', False)
            done = act.get('completed', False)
            bg_col = get_color_from_hex('#D4AF37ff') if is_anchor else C['card']
            
            card = Card(color=bg_col, radius=12, pad=dp(12), orientation='horizontal', 
                        spacing=dp(10), size_hint_y=None, height=dp(70))
            
            chk = QBtn(text='Done' if done else '[ ]', bg=C['success'] if done else C['card3'], 
                       size=18, h=dp(46), radius=8, size_hint_x=None, width=dp(60))
            
            def _tog(b, a=act):
                a['completed'] = not a.get('completed', False)
                b.text = 'Done' if a['completed'] else '[ ]'
                b.set_color(C['success'] if a['completed'] else C['card3'])
                save_data(["structure"])
                
            chk.bind(on_press=_tog)
            card.add_widget(chk)

            info = BoxLayout(orientation='vertical', spacing=dp(2))
            title_col = get_color_from_hex('#000000ff') if is_anchor else C['text']
            info.add_widget(QLabel(text=act.get('name', ''), size=15, bold=is_anchor, color=title_col))
            if act.get('mva'):
                sub_col = get_color_from_hex('#333333ff') if is_anchor else C['text2']
                info.add_widget(QLabel(text=f"MVA: {act['mva'].get('name', '')}", size=11, color=sub_col))
            
            card.add_widget(info)
            grid.add_widget(card)
        
        self.root_box.add_widget(sv)

    def on_pre_enter(self): self.on_enter_refresh()

# ═══════════════════════════════════════════════════════════
# TIME-BLOCK ROUTINES VIEWER
# ═══════════════════════════════════════════════════════════
class TimeBlockScreen(Screen):
    def __init__(self, **kw):
        super().__init__(name='time_block', **kw)
        self.root_box = BoxLayout(orientation='vertical')
        _apply_bg(self.root_box, C['bg'])
        self.add_widget(self.root_box)

    def on_enter_refresh(self):
        self.root_box.clear_widgets()
        hdr = BoxLayout(orientation='horizontal', size_hint_y=None, height=dp(58), padding=[dp(14), dp(10)])
        _apply_bg(hdr, C['card2'])
        hdr.add_widget(QLabel(text='Time-Block Routines', size=17, bold=True, color=C['accent']))
        
        # New Native Create Button
        add_btn = QBtn(text='+ New', bg=C['success'], size_hint_x=None, width=dp(70), size=13)
        add_btn.bind(on_press=self._create_native_routine)
        hdr.add_widget(add_btn)
        
        self.root_box.add_widget(hdr)

        sv = ScrollView()
        grid = GridLayout(cols=1, spacing=dp(12), padding=[dp(10), dp(10)], size_hint_y=None)
        grid.bind(minimum_height=grid.setter('height'))
        sv.add_widget(grid)

        tb_data = state.get('tb_routines', {})
        if not tb_data:
            ec = Card(color=C['card'], size_hint_y=None, height=dp(110), orientation='vertical')
            ec.add_widget(QLabel(text='No Routines.\nCreate one or sync from Quilo.', size=14, color=C['text2'], halign='center'))
            grid.add_widget(ec)
        else:
            override = state.get('tb_today_override')
            for r_name, r_data in tb_data.items():
                is_active = (override == r_name) or (not override and r_data.get('is_daily'))
                card = Card(color=C['green_bg'] if is_active else C['card'], radius=14, pad=dp(12),
                            orientation='vertical', spacing=dp(6), size_hint_y=None, height=dp(90))
                
                info = BoxLayout(orientation='horizontal')
                info.add_widget(QLabel(text=r_name, size=15, bold=True, color=C['success'] if is_active else C['text']))
                if is_active:
                    info.add_widget(QLabel(text='[ACTIVE]', size=10, bold=True, color=C['warning'], halign='right'))
                card.add_widget(info)
                
                block_count = len(r_data.get('blocks', []))
                
                actions = BoxLayout(orientation='horizontal', spacing=dp(10))
                actions.add_widget(QLabel(text=f"{block_count} Blocks", size=12, color=C['text2']))
                
                edit_btn = QBtn(text='Edit', bg=C['card3'], size_hint_x=None, width=dp(60), h=dp(30))
                edit_btn.bind(on_press=lambda x, n=r_name: self._edit_routine(n))
                actions.add_widget(edit_btn)
                
                card.add_widget(actions)
                grid.add_widget(card)

        self.root_box.add_widget(sv)

    def _create_native_routine(self, *args):
        # Open the input popup to ask for the routine name
        input_popup('New Time-Block Routine', 'e.g. Morning Focus, Weekend...', self._on_routine_name_entered)

    def _on_routine_name_entered(self, name):
        name = name.strip()
        if not name:
            return
            
        # Safely fetch or initialize tb_routines
        tb_routines = state.get('tb_routines')
        if not isinstance(tb_routines, dict):
            tb_routines = {}
            state['tb_routines'] = tb_routines
            
        # Prevent overwriting an existing routine
        if name in tb_routines:
            info_popup('Error', 'A routine with that name already exists.')
            return
            
        # Initialize the new routine
        tb_routines[name] = {
            "is_daily": False,
            "blocks": []
        }
        save_data(["tb_routines"])
        
        # Navigate to the editor screen with the new name
        if sm_ref:
            editor = sm_ref.get_screen('tb_editor')
            editor.current_routine_name = name
            editor.on_enter_refresh()
            sm_ref.current = 'tb_editor'

    def _edit_routine(self, r_name):
        if sm_ref:
            editor = sm_ref.get_screen('tb_editor')
            editor.current_routine_name = r_name
            sm_ref.current = 'tb_editor'

    def on_pre_enter(self): self.on_enter_refresh()

# ═══════════════════════════════════════════════════════════
# PROPER BLOCK STUDY SCREEN (Vertical Progression Map)
# ═══════════════════════════════════════════════════════════
class BlockStudyScreen(Screen):
    def __init__(self, **kw):
        super().__init__(name='block_study', **kw)
        self.root_box = BoxLayout(orientation='vertical')
        _apply_bg(self.root_box, C['bg'])
        self.add_widget(self.root_box)
        
        # State tracking for the map
        self.sequence = [] 
        self.current_step = 0
        self.is_running = False
        self.time_left = 0
        self._timer_event = None

    def on_enter_refresh(self):
        self.root_box.clear_widgets()
        
        # Header
        hdr = BoxLayout(orientation='horizontal', size_hint_y=None, height=dp(58), padding=[dp(14), dp(10)])
        _apply_bg(hdr, C['card2'])
        hdr.add_widget(QLabel(text='Block Study Sequence', size=17, bold=True, color=C['accent2']))
        self.root_box.add_widget(hdr)

        if not self.sequence:
            self._render_setup()
        else:
            self._render_progression_map()

    def _render_setup(self):
        inner = BoxLayout(orientation='vertical', padding=dp(20), spacing=dp(14))
        
        inner.add_widget(QLabel(text='Number of Study Blocks:', size=14, bold=True, size_hint_y=None, height=dp(20)))
        self.blocks_input = TextInput(text='4', multiline=False, background_color=C['card3'], foreground_color=C['text'], size_hint_y=None, height=dp(46))
        inner.add_widget(self.blocks_input)

        inner.add_widget(QLabel(text='Study (min) / Break (min):', size=14, bold=True, size_hint_y=None, height=dp(20)))
        row = BoxLayout(spacing=dp(10), size_hint_y=None, height=dp(46))
        self.work_input = TextInput(text='50', multiline=False, background_color=C['card3'], foreground_color=C['text'])
        self.break_input = TextInput(text='10', multiline=False, background_color=C['card3'], foreground_color=C['text'])
        row.add_widget(self.work_input)
        row.add_widget(self.break_input)
        inner.add_widget(row)

        inner.add_widget(Sp())
        
        start_btn = QBtn(text='Generate & Start Sequence', bg=C['accent2'], h=dp(56), radius=12)
        start_btn.bind(on_press=self._generate_sequence)
        inner.add_widget(start_btn)

        self.root_box.add_widget(inner)

    def _generate_sequence(self, *args):
        try:
            blocks = int(self.blocks_input.text.strip())
            w_min = int(self.work_input.text.strip())
            b_min = int(self.break_input.text.strip())
        except:
            info_popup('Invalid Input', 'Please enter valid integers.')
            return

        self.sequence = []
        for i in range(blocks):
            self.sequence.append({"type": "study", "duration": w_min * 60, "name": f"Study Block {i+1}", "status": "pending"})
            if i < blocks - 1:
                self.sequence.append({"type": "break", "duration": b_min * 60, "name": f"Break {i+1}", "status": "pending"})
        
        self.current_step = 0
        self.is_running = False
        self.time_left = self.sequence[self.current_step]["duration"]
        self.on_enter_refresh()

    def _render_progression_map(self):
        # Timer Display
        timer_box = BoxLayout(orientation='vertical', size_hint_y=None, height=dp(120), padding=dp(10))
        _apply_bg(timer_box, C['card'])
        
        current_step_data = self.sequence[self.current_step]
        mins, secs = divmod(self.time_left, 60)
        
        timer_color = C['accent2'] if current_step_data['type'] == 'study' else C['success']
        self.lbl_time = QLabel(text=f"{int(mins):02d}:{int(secs):02d}", size=48, bold=True, color=timer_color, halign='center')
        timer_box.add_widget(self.lbl_time)
        
        controls = BoxLayout(orientation='horizontal', spacing=dp(10), size_hint_y=None, height=dp(40))
        self.btn_play = QBtn(text='Pause' if self.is_running else 'Start', bg=C['accent2'], radius=8)
        self.btn_play.bind(on_press=self._toggle_timer)
        controls.add_widget(self.btn_play)
        
        btn_stop = QBtn(text='End Sequence', bg=C['card3'], radius=8)
        btn_stop.bind(on_press=self._end_sequence)
        controls.add_widget(btn_stop)
        
        timer_box.add_widget(controls)
        self.root_box.add_widget(timer_box)

        # Vertical Progression Map (Bullet Points)
        sv = ScrollView()
        grid = GridLayout(cols=1, spacing=dp(0), padding=[dp(20), dp(10)], size_hint_y=None)
        grid.bind(minimum_height=grid.setter('height'))
        
        for idx, step in enumerate(self.sequence):
            row = BoxLayout(orientation='horizontal', size_hint_y=None, height=dp(50))
            
            # Bullet/Line graphic column
            graphic_col = FloatLayout(size_hint_x=None, width=dp(40))
            
            color = C['text3'] # Default pending
            if idx < self.current_step: color = C['success'] # Done
            elif idx == self.current_step: color = C['accent2'] # Active

            bullet = QLabel(text='●', size=20, color=color, pos_hint={'center_x': 0.5, 'center_y': 0.5})
            graphic_col.add_widget(bullet)
            
            # Draw connecting line to the next item
            if idx < len(self.sequence) - 1:
                line = Widget(size_hint=(None, None), size=(dp(2), dp(50)), pos_hint={'center_x': 0.5, 'y': -0.5})
                _apply_bg(line, C['text3'] if idx >= self.current_step else C['success'])
                graphic_col.add_widget(line)
                
            row.add_widget(graphic_col)
            
            # Text column
            text_col = BoxLayout(orientation='vertical', padding=[dp(10), 0, 0, 0])
            title_color = C['text'] if idx == self.current_step else C['text2']
            boldness = True if idx == self.current_step else False
            text_col.add_widget(QLabel(text=step['name'], size=14, bold=boldness, color=title_color))
            
            dur_text = f"{step['duration'] // 60} min"
            if idx == self.current_step: dur_text += "  ← ACTIVE"
            elif idx < self.current_step: dur_text += "  ✓ DONE"
            
            text_col.add_widget(QLabel(text=dur_text, size=11, color=color))
            row.add_widget(text_col)
            
            grid.add_widget(row)
            
        sv.add_widget(grid)
        self.root_box.add_widget(sv)

    def _toggle_timer(self, *args):
        if self.is_running:
            self.is_running = False
            self.btn_play.text = 'Resume'
            if self._timer_event: self._timer_event.cancel()
        else:
            self.is_running = True
            self.btn_play.text = 'Pause'
            self._timer_event = Clock.schedule_interval(self._tick, 1)

    def _tick(self, dt):
        if self.time_left > 0:
            self.time_left -= 1
            mins, secs = divmod(self.time_left, 60)
            self.lbl_time.text = f"{int(mins):02d}:{int(secs):02d}"
        else:
            self._timer_event.cancel()
            self.is_running = False
            
            if self.current_step < len(self.sequence) - 1:
                self.current_step += 1
                self.time_left = self.sequence[self.current_step]["duration"]
                self.on_enter_refresh() # Re-render map to move the active bullet down
            else:
                info_popup('Sequence Complete', 'Great job! You finished the Block Study.')
                self._end_sequence()

    def _end_sequence(self, *args):
        if self._timer_event: self._timer_event.cancel()
        self.sequence = []
        self.on_enter_refresh()

    def on_pre_enter(self): self.on_enter_refresh()

# ═══════════════════════════════════════════════════════════
# TIME-BLOCK EDITOR SCREEN (Native Tablet Creation)
# ═══════════════════════════════════════════════════════════
class TimeBlockEditorScreen(Screen):
    def __init__(self, **kw):
        super().__init__(name='tb_editor', **kw)
        self.root_box = BoxLayout(orientation='vertical')
        _apply_bg(self.root_box, C['bg'])
        self.add_widget(self.root_box)
        self.current_routine_name = ""
        self.current_view = 'blocks'       # 'blocks' or 'activities'
        self.current_block_name = ""

    def on_enter_refresh(self):
        if self.current_view == 'blocks':
            self._render_blocks_view()
        else:
            self._render_activities_view()

    # ─── VIEW 1: BLOCKS ────────────────────────────────────────────
    def _render_blocks_view(self):
        self.root_box.clear_widgets()
        
        # Header
        hdr = BoxLayout(orientation='horizontal', size_hint_y=None, height=dp(58), padding=[dp(14), dp(10)])
        _apply_bg(hdr, C['card2'])
        bb = QBtn(text='< Routines', bg=C['card3'], size_hint_x=None, width=dp(100), size=12)
        bb.bind(on_press=lambda *_: setattr(sm_ref, 'current', 'time_block'))
        hdr.add_widget(bb)
        hdr.add_widget(QLabel(text=f'  Edit: {self.current_routine_name}', size=16, bold=True, color=C['accent']))
        
        del_r_btn = QBtn(text='Delete Routine', bg=C['danger'], size_hint_x=None, width=dp(120), size=12)
        del_r_btn.bind(on_press=self._delete_routine_prompt)
        hdr.add_widget(del_r_btn)
        self.root_box.add_widget(hdr)

        # Controls & Settings
        r_data = state.get('tb_routines', {}).get(self.current_routine_name, {})
        is_daily = r_data.get('is_daily', False)

        ctrl_box = BoxLayout(orientation='horizontal', size_hint_y=None, height=dp(70), padding=dp(15), spacing=dp(15))
        _apply_bg(ctrl_box, C['card'])
        
        add_block_btn = QBtn(text='+ Add Block', bg=C['success'])
        add_block_btn.bind(on_press=self._add_block_popup)
        
        daily_btn = QBtn(text='Daily: ON' if is_daily else 'Daily: OFF', bg=C['warning'] if is_daily else C['card3'])
        def _toggle_daily(*_):
            r_data['is_daily'] = not is_daily
            save_data(["structure"])
            self.on_enter_refresh()
        daily_btn.bind(on_press=_toggle_daily)
        
        ctrl_box.add_widget(add_block_btn)
        ctrl_box.add_widget(daily_btn)
        self.root_box.add_widget(ctrl_box)
        self.root_box.add_widget(Widget(size_hint_y=None, height=dp(10)))

        # Blocks List
        sv = ScrollView()
        grid = GridLayout(cols=1, spacing=dp(10), padding=[dp(10), dp(10)], size_hint_y=None)
        grid.bind(minimum_height=grid.setter('height'))
        sv.add_widget(grid)
        self.root_box.add_widget(sv)

        blocks = r_data.get('blocks', [])
        if not blocks:
            grid.add_widget(QLabel(text='No blocks created yet. Tap "+ Add Block".', size=14, color=C['text2'], halign='center', size_hint_y=None, height=dp(60)))

        for b in blocks:
            card = Card(color=C['card2'], radius=12, pad=dp(12), orientation='horizontal', spacing=dp(10), size_hint_y=None, height=dp(80))
            
            info = BoxLayout(orientation='vertical', spacing=dp(4))
            info.add_widget(QLabel(text=b.get('name', 'Block'), size=16, bold=True))
            act_count = len(b.get('activities', []))
            info.add_widget(QLabel(text=f"⏰ {b.get('range', '00:00 - 00:00')}  |  {act_count} Activities", size=12, color=C['text2']))
            card.add_widget(info)
            
            btn_box = BoxLayout(orientation='horizontal', spacing=dp(8), size_hint_x=None, width=dp(150))
            
            edit_btn = QBtn(text='Activities ▶', bg=C['accent'], size=12)
            edit_btn.bind(on_press=lambda x, bn=b['name']: self._open_block_activities(bn))
            
            del_btn = QBtn(text='X', bg=C['danger'], size=14, size_hint_x=None, width=dp(40))
            del_btn.bind(on_press=lambda x, bn=b['name']: self._delete_block_prompt(bn))
            
            btn_box.add_widget(edit_btn)
            btn_box.add_widget(del_btn)
            card.add_widget(btn_box)
            
            grid.add_widget(card)

    def _open_block_activities(self, block_name):
        self.current_block_name = block_name
        self.current_view = 'activities'
        self.on_enter_refresh()

    # ─── VIEW 2: ACTIVITIES ─────────────────────────────────────────
    def _render_activities_view(self):
        self.root_box.clear_widgets()
        
        # Header
        hdr = BoxLayout(orientation='horizontal', size_hint_y=None, height=dp(58), padding=[dp(14), dp(10)])
        _apply_bg(hdr, C['card2'])
        bb = QBtn(text='< Blocks', bg=C['card3'], size_hint_x=None, width=dp(90), size=12)
        def _go_back(*_):
            self.current_view = 'blocks'
            self.on_enter_refresh()
        bb.bind(on_press=_go_back)
        hdr.add_widget(bb)
        hdr.add_widget(QLabel(text=f'  Block: {self.current_block_name}', size=16, bold=True, color=C['accent2']))
        
        add_act_btn = QBtn(text='+ Add Activity', bg=C['purple'], size_hint_x=None, width=dp(130), size=12)
        add_act_btn.bind(on_press=self._add_activity_popup)
        hdr.add_widget(add_act_btn)
        self.root_box.add_widget(hdr)

        # Activities List
        sv = ScrollView()
        grid = GridLayout(cols=1, spacing=dp(8), padding=[dp(10), dp(10)], size_hint_y=None)
        grid.bind(minimum_height=grid.setter('height'))
        sv.add_widget(grid)
        self.root_box.add_widget(sv)

        r_data = state['tb_routines'].get(self.current_routine_name, {})
        blocks = r_data.get('blocks', [])
        block = next((b for b in blocks if b['name'] == self.current_block_name), None)
        
        if not block:
            self.current_view = 'blocks'
            self.on_enter_refresh()
            return

        activities = block.get('activities', [])
        if not activities:
            grid.add_widget(QLabel(text='No activities yet. Tap "+ Add Activity".', size=14, color=C['text2'], halign='center', size_hint_y=None, height=dp(50)))

        for idx, a in enumerate(activities):
            is_anchor = a.get('is_anchor', False)
            bg_col = get_color_from_hex('#D4AF3715') if is_anchor else C['card']
            
            card = Card(color=bg_col, radius=10, pad=dp(12), orientation='horizontal', spacing=dp(10), size_hint_y=None, height=dp(80))
            
            info = BoxLayout(orientation='vertical', spacing=dp(4))
            name_str = f"⚓ {a['name']}" if is_anchor else a['name']
            info.add_widget(QLabel(text=name_str, size=15, bold=True, color=get_color_from_hex('#D4AF37ff') if is_anchor else C['text']))
            
            dur_mva_str = f"{a.get('duration', 0)} mins"
            if a.get('mva'):
                dur_mva_str += f"  |  MVA: {a['mva']['name']} ({a['mva']['duration']}m)"
            info.add_widget(QLabel(text=dur_mva_str, size=12, color=C['warning'] if a.get('mva') else C['text2']))
            card.add_widget(info)
            
            btn_box = BoxLayout(orientation='horizontal', spacing=dp(6), size_hint_x=None, width=dp(160))
            
            anchor_btn = QBtn(text='⚓', bg=C['warning'] if is_anchor else C['card3'], size=14, size_hint_x=None, width=dp(40))
            def _toggle_anchor(btn, act=a):
                act['is_anchor'] = not act.get('is_anchor', False)
                save_data(["structure"])
                self.on_enter_refresh()
            anchor_btn.bind(on_press=_toggle_anchor)

            mva_btn = QBtn(text='MVA ✎', bg=C['accent2'], size=11, size_hint_x=None, width=dp(70))
            mva_btn.bind(on_press=lambda x, act=a: self._mva_popup(act))
            
            del_btn = QBtn(text='X', bg=C['danger'], size=12, size_hint_x=None, width=dp(40))
            del_btn.bind(on_press=lambda x, i=idx: self._delete_activity(i))
            
            btn_box.add_widget(anchor_btn)
            btn_box.add_widget(mva_btn)
            btn_box.add_widget(del_btn)
            card.add_widget(btn_box)
            
            grid.add_widget(card)

    # ─── POPUPS & ACTIONS ───────────────────────────────────────────
    def _add_block_popup(self, *_):
        body = BoxLayout(orientation='vertical', spacing=dp(10), padding=dp(20))
        _apply_bg(body, C['card'])
        
        body.add_widget(QLabel(text='Block Name', size=12, color=C['text2'], size_hint_y=None, height=dp(20)))
        n_in = TextInput(multiline=False, background_color=C['card3'], foreground_color=C['text'], size_hint_y=None, height=dp(40))
        body.add_widget(n_in)
        
        body.add_widget(QLabel(text='Time Range (e.g. 09:00 - 11:00)', size=12, color=C['text2'], size_hint_y=None, height=dp(20)))
        t_in = TextInput(multiline=False, background_color=C['card3'], foreground_color=C['text'], size_hint_y=None, height=dp(40))
        body.add_widget(t_in)
        
        err = QLabel(text='', size=10, color=C['danger'], size_hint_y=None, height=dp(20))
        body.add_widget(err)
        
        p = [None]
        row = BoxLayout(spacing=dp(10), size_hint_y=None, height=dp(40))
        cb = QBtn(text='Cancel', bg=C['card3'])
        sb = QBtn(text='Save', bg=C['success'])
        
        def _save(*_):
            name = n_in.text.strip()
            trange = t_in.text.strip()
            if not name or not trange:
                err.text = "Fields cannot be empty."
                return
            
            if not parse_24h_range(trange):
                err.text = "Invalid format. Use HH:MM - HH:MM"
                return
                
            r_data = state['tb_routines'][self.current_routine_name]
            if any(b['name'] == name for b in r_data.get('blocks', [])):
                err.text = "Block name already exists."
                return
                
            r_data.setdefault('blocks', []).append({
                "name": name,
                "range": trange,
                "activities": []
            })
            save_data(["structure"])
            p[0].dismiss()
            self.on_enter_refresh()
            
        cb.bind(on_press=lambda *_: p[0].dismiss())
        sb.bind(on_press=_save)
        row.add_widget(cb); row.add_widget(sb)
        body.add_widget(row)
        
        p[0] = make_popup('Add Block', body, (0.8, 0.55))
        p[0].open()

    def _add_activity_popup(self, *_):
        body = BoxLayout(orientation='vertical', spacing=dp(10), padding=dp(20))
        _apply_bg(body, C['card'])
        
        body.add_widget(QLabel(text='Activity Name', size=12, color=C['text2'], size_hint_y=None, height=dp(20)))
        n_in = TextInput(multiline=False, background_color=C['card3'], foreground_color=C['text'], size_hint_y=None, height=dp(40))
        body.add_widget(n_in)
        
        body.add_widget(QLabel(text='Duration (mins)', size=12, color=C['text2'], size_hint_y=None, height=dp(20)))
        d_in = TextInput(multiline=False, background_color=C['card3'], foreground_color=C['text'], size_hint_y=None, height=dp(40))
        body.add_widget(d_in)
        
        err = QLabel(text='', size=10, color=C['danger'], size_hint_y=None, height=dp(20))
        body.add_widget(err)
        
        p = [None]
        row = BoxLayout(spacing=dp(10), size_hint_y=None, height=dp(40))
        cb = QBtn(text='Cancel', bg=C['card3'])
        sb = QBtn(text='Save', bg=C['success'])
        
        def _save(*_):
            name = n_in.text.strip()
            try:
                dur = int(d_in.text.strip())
            except:
                err.text = "Duration must be a valid number."
                return
            
            if not name or dur <= 0:
                err.text = "Invalid name or duration."
                return
                
            r_data = state['tb_routines'][self.current_routine_name]
            block = next((b for b in r_data['blocks'] if b['name'] == self.current_block_name), None)
            
            block.setdefault('activities', []).append({
                "name": name,
                "duration": dur,
                "mva": None,
                "is_anchor": False,
                "completed": False
            })
            save_data(["structure"])
            p[0].dismiss()
            self.on_enter_refresh()
            
        cb.bind(on_press=lambda *_: p[0].dismiss())
        sb.bind(on_press=_save)
        row.add_widget(cb); row.add_widget(sb)
        body.add_widget(row)
        
        p[0] = make_popup('Add Activity', body, (0.8, 0.55))
        p[0].open()

    def _mva_popup(self, act):
        body = BoxLayout(orientation='vertical', spacing=dp(10), padding=dp(20))
        _apply_bg(body, C['card'])
        
        body.add_widget(QLabel(text='MVA Name (Minimum Viable Alternative)', size=12, color=C['text2'], size_hint_y=None, height=dp(20)))
        n_in = TextInput(multiline=False, background_color=C['card3'], foreground_color=C['text'], size_hint_y=None, height=dp(40))
        if act.get('mva'): n_in.text = act['mva']['name']
        body.add_widget(n_in)
        
        body.add_widget(QLabel(text='MVA Duration (mins)', size=12, color=C['text2'], size_hint_y=None, height=dp(20)))
        d_in = TextInput(multiline=False, background_color=C['card3'], foreground_color=C['text'], size_hint_y=None, height=dp(40))
        if act.get('mva'): d_in.text = str(act['mva']['duration'])
        body.add_widget(d_in)
        
        err = QLabel(text='', size=10, color=C['danger'], size_hint_y=None, height=dp(20))
        body.add_widget(err)
        
        p = [None]
        row = BoxLayout(spacing=dp(10), size_hint_y=None, height=dp(40))
        cb = QBtn(text='Cancel', bg=C['card3'])
        
        # If an MVA exists, allow clearing it
        clear_btn = QBtn(text='Clear', bg=C['danger']) if act.get('mva') else None
        
        sb = QBtn(text='Save', bg=C['success'])
        
        def _save(*_):
            name = n_in.text.strip()
            try:
                dur = int(d_in.text.strip())
            except:
                err.text = "Duration must be a valid number."
                return
            
            if not name or dur <= 0:
                err.text = "Invalid name or duration."
                return
                
            act['mva'] = {"name": name, "duration": dur}
            save_data(["structure"])
            p[0].dismiss()
            self.on_enter_refresh()
            
        def _clear(*_):
            act['mva'] = None
            save_data(["structure"])
            p[0].dismiss()
            self.on_enter_refresh()
            
        cb.bind(on_press=lambda *_: p[0].dismiss())
        sb.bind(on_press=_save)
        
        row.add_widget(cb)
        if clear_btn:
            clear_btn.bind(on_press=_clear)
            row.add_widget(clear_btn)
        row.add_widget(sb)
        body.add_widget(row)
        
        p[0] = make_popup('Edit MVA', body, (0.8, 0.55))
        p[0].open()

    def _delete_routine_prompt(self, *_):
        def _do_del():
            state['tb_routines'].pop(self.current_routine_name, None)
            if state.get('tb_today_override') == self.current_routine_name:
                state['tb_today_override'] = None
            save_data(["structure"])
            if sm_ref:
                sm_ref.current = 'time_block'
        confirm_popup('Delete Routine', f'Are you sure you want to delete routine "{self.current_routine_name}"?', _do_del)

    def _delete_block_prompt(self, block_name):
        def _do_del():
            r_data = state['tb_routines'][self.current_routine_name]
            r_data['blocks'] = [b for b in r_data['blocks'] if b['name'] != block_name]
            save_data(["structure"])
            self.on_enter_refresh()
        confirm_popup('Delete Block', f'Delete block "{block_name}" and all its activities?', _do_del)

    def _delete_activity(self, idx):
        def _do_del():
            r_data = state['tb_routines'][self.current_routine_name]
            block = next((b for b in r_data['blocks'] if b['name'] == self.current_block_name), None)
            if block and idx < len(block['activities']):
                block['activities'].pop(idx)
                save_data(["structure"])
                self.on_enter_refresh()
        confirm_popup('Delete Activity', 'Delete this activity?', _do_del)

    def on_pre_enter(self): self.on_enter_refresh()
    
# ═══════════════════════════════════════════════════════════
# MAIN ENTRY
# ═══════════════════════════════════════════════════════════
def get_main_widget():
    global sm_ref, sidebar_ref, _last_touch_time
    os.makedirs("/sdcard/Quilo", exist_ok=True)
    _brain_log("=== brain.py starting ===")
    load_data()
    if not ensure_data_file():
        _brain_log("WARNING: quilo_data.json still missing after load_data")
    check_daily_reset()    # apply any missed midnight reset on startup
    check_weekly_reset()   # apply any missed weekly reset on startup
    check_streak_status()
    _cleanup_past_exams()
    save_data(["study"])

    root = BoxLayout(orientation='horizontal')
    _apply_bg(root, C['bg'])

    sm_ref = ScreenManager(transition=NoTransition())
    for Scr in [HomeScreen, TodayScreen, RoutinesScreen, WeeklyScreen,
                DayEditorScreen, PomodoroScreen, SelfStudyScreen, ExamsScreen,
                ActivitySetsScreen, SpacedRepetitionScreen,
                SyncScreen, ScreenSaverScreen, CurrentBlockScreen, 
                TimeBlockScreen, TimeBlockEditorScreen, BlockStudyScreen]:
        sm_ref.add_widget(Scr())

    sidebar_ref = Sidebar(sm_ref)
    root.add_widget(sidebar_ref)
    root.add_widget(sm_ref)

    sm_ref.bind(current=_on_screen_change)
    sm_ref.current = 'home'
    sm_ref.get_screen('home').on_enter_refresh()
    Clock.schedule_once(lambda dt: sidebar_ref.go('home', C['text3']), 0.15)

    # Idle / screensaver
    _last_touch_time[0] = time.time()
    Window.bind(on_touch_down=lambda w, t: _reset_idle())
    Clock.schedule_interval(_idle_check, 5)

    # Activity notifications
    bg_schedule('activity_notif',  _check_activity_notification, 60)
    bg_schedule('study_block_notif', _check_study_block_notification, 60)
    # SR auto-review nudge (10 min after startup)
    Clock.schedule_once(_auto_show_sr_review, 600)

    # Periodic resets
    bg_schedule('sync_push', _check_sync_push, 2)
    bg_schedule('sync_pull', _check_sync_pull, 1)
    def _schedule_midnight_check(dt=None):
        now = datetime.now()
        midnight = (now + timedelta(days=1)).replace(
            hour=0, minute=0, second=0, microsecond=0)
        secs_until = (midnight - now).total_seconds() + 90
        check_daily_reset()    # zero today_study_time for the new day
        check_weekly_reset()   # zero weekly total if a new week started
        _sr_process_missed()
        Clock.schedule_once(_schedule_midnight_check, secs_until)


    Clock.schedule_once(_schedule_midnight_check, 0)

    def _on_pause(*args):
        # When the user presses the power button or home
        suspend_bg()
        save_data(["study"])
        return True # Allows the app to stay in RAM
    
    def _on_resume(*args):
        save_data(["study"])
        save_data(["study"])
        resume_bg()
        _sr_process_missed()
    Window.bind(on_pause=_on_pause)    
    Window.bind(on_resume=_on_resume)

    return root
