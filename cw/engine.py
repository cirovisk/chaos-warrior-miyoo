"""Chaos Warrior native RPG Maker MZ runtime (backed by _cw_native.so)."""
import csv
import json
import math
import os
import random
import re
import sys

import _cw_native as nat

CW_W = 816
CW_H = 624
TILE = 48

BTN_UP = 0
BTN_DOWN = 1
BTN_LEFT = 2
BTN_RIGHT = 3
BTN_OK = 4
BTN_CANCEL = 5
BTN_MENU = 6
BTN_SHIFT = 7
BTN_PAGEUP = 8
BTN_PAGEDOWN = 9

BTN_NAME_TO_IDX = {
    "up": BTN_UP, "down": BTN_DOWN, "left": BTN_LEFT, "right": BTN_RIGHT,
    "ok": BTN_OK, "cancel": BTN_CANCEL, "menu": BTN_MENU, "shift": BTN_SHIFT,
    "pageup": BTN_PAGEUP, "pagedown": BTN_PAGEDOWN,
}

DIR_DX = {2: 0, 4: -1, 6: 1, 8: 0}
DIR_DY = {2: 1, 4: 0, 6: 0, 8: -1}
DIR_ROW = {2: 0, 4: 1, 6: 2, 8: 3}

TEXT_COLORS = [
    0xFFFFFF, 0x20A0D6, 0xFF784C, 0x66CC40, 0x99CCFF, 0xCCC0FF, 0xFFFFA0, 0x808080,
    0xC0C0C0, 0x2080CC, 0xFF3810, 0x00A010, 0x3E9ADE, 0xA098FF, 0xFFCC20, 0x000000,
    0x84AAFF, 0xFFFF40, 0xFF2020, 0x202040, 0xE08040, 0xF0C040, 0x4080C0, 0x40C0F0,
    0x80FF80, 0xC08080, 0x8080FF, 0xFF80FF, 0x00A040, 0x00E060, 0xA060E0, 0xC080FF,
]


class AssetManager:
    def __init__(self, app_dir):
        self.app_dir = app_dir
        self.surfaces = {}
        self.font_img = None
        self.font_map = {}
        self.win_img = None
        self.icon_img = None
        self._load_core()

    def _load_core(self):
        self.win_img = self.get_img("system", "window")
        self.icon_img = self.get_img("system", "IconSet")
        self.font_img = self.get_img("system", "lolfont")
        fjson = os.path.join(self.app_dir, "data", "BitmapFonts", "lolfont.json")
        if os.path.isfile(fjson):
            with open(fjson, "r", encoding="utf-8") as f:
                self.font_map = json.load(f)

    def get_img(self, folder, name):
        if not name:
            return None
        key = (folder, name)
        if key in self.surfaces:
            return self.surfaces[key]
        base = os.path.join(self.app_dir, "img", folder, name)
        path = base if os.path.isfile(base) else base + ".png"
        if not os.path.isfile(path):
            fdir = os.path.join(self.app_dir, "img", folder)
            if os.path.isdir(fdir):
                target = (name + ".png").lower()
                for fn in os.listdir(fdir):
                    if fn.lower() == target or fn.lower() == name.lower():
                        path = os.path.join(fdir, fn)
                        break
        surf = nat.load_png(path) if os.path.isfile(path) else None
        if len(self.surfaces) > 120:
            self.surfaces.clear()
        self.surfaces[key] = surf
        return surf

    def get_audio_path(self, folder, name):
        if not name:
            return None
        fdir = os.path.join(self.app_dir, "audio", folder)
        for ext in (".ogg", ".wav"):
            p = os.path.join(fdir, name + ext)
            if os.path.isfile(p):
                return p
        if os.path.isdir(fdir):
            t1, t2 = (name + ".ogg").lower(), (name + ".wav").lower()
            for fn in os.listdir(fdir):
                fl = fn.lower()
                if fl == t1 or fl == t2:
                    return os.path.join(fdir, fn)
        return None

    def draw_text(self, text, x, y, color=0xFFFFFF, scale=1.0, max_w=0):
        if not self.font_img or not text:
            return 0
        s = str(text)
        cx = int(x)
        cy = int(y)
        cur_col = color
        i = 0
        n = len(s)
        while i < n:
            ch = s[i]
            if ch == "\n":
                cx = int(x)
                cy += int(24 * scale)
                i += 1
                continue
            if ch == "\\" and i + 1 < n:
                nxt = s[i + 1].upper()
                if nxt == "C" and i + 2 < n and s[i + 2] == "[":
                    end = s.find("]", i + 3)
                    if end != -1:
                        try:
                            cidx = int(s[i + 3 : end])
                            cur_col = TEXT_COLORS[cidx % len(TEXT_COLORS)]
                        except ValueError:
                            pass
                        i = end + 1
                        continue
                elif nxt in ("I", ".", "|", "^", "!", "{", "}"):
                    if i + 2 < n and s[i + 2] == "[":
                        end = s.find("]", i + 3)
                        if end != -1:
                            i = end + 1
                            continue
                    i += 2
                    continue
            if ch == " ":
                cx += int(10 * scale)
                i += 1
                continue
            g = self.font_map.get(ch) or self.font_map.get(ch.upper())
            if g:
                sw, sh = g["sw"], g["sh"]
                dw = max(1, int(sw * scale))
                dh = max(1, int(sh * scale))
                if max_w > 0 and cx + dw > x + max_w:
                    cx = int(x)
                    cy += int(24 * scale)
                nat.blit_scaled(self.font_img, cx + 2, cy + 2, dw, dh, g["sx"], g["sy"], sw, sh, 180, 0x000000)
                nat.blit_scaled(self.font_img, cx, cy, dw, dh, g["sx"], g["sy"], sw, sh, 255, cur_col)
                cx += dw + int(2 * scale)
            else:
                cx += int(10 * scale)
            i += 1
        return cx - int(x)


class FormulaProxy:
    """Exposes RPG Maker MZ battler stats (a.atk, a.def, a.mat, etc.) to damage formulas."""
    def __init__(self, stats):
        self.__dict__.update(stats)


def eval_damage_formula(formula, attacker, defender, variables):
    if not formula:
        return 0
    # Replace JS `.def` (Python keyword!) with `._def` and Math.* helpers
    expr = re.sub(r"\.def\b", "._def", formula)
    expr = expr.replace("Math.max", "max").replace("Math.min", "min").replace("Math.floor", "int")
    expr = expr.replace("Math.ceil", "math.ceil").replace("Math.abs", "abs").replace("Math.random()", "random.random()")
    expr = expr.replace("&&", " and ").replace("||", " or ")
    # Convert simple JS ternary `cond ? x : y` if present
    v_proxy = type("V", (), {"__getitem__": lambda self, k: variables.get(k, 0)})()
    env = {"__builtins__": {}, "a": attacker, "b": defender, "v": v_proxy, "max": max, "min": min, "int": int, "abs": abs, "math": math, "random": random}
    try:
        val = float(eval(expr, env, {}))
        return int(round(val))
    except Exception:
        return max(1, int(attacker.atk * 4 - defender._def * 2))


class ActorState:
    def __init__(self, db, actor_id):
        self.db = db
        self.id = actor_id
        ad = db.actors[actor_id]
        self.name = ad["name"]
        self.class_id = ad["classId"]
        self.level = ad["initialLevel"]
        self.exp = 0
        self.character_name = ad["characterName"]
        self.character_index = ad["characterIndex"]
        self.face_name = ad["faceName"]
        self.face_index = ad["faceIndex"]
        self.equips = list(ad["equips"])
        while len(self.equips) < 5:
            self.equips.append(0)
        self.skills = set()
        self.states = set()
        self._init_skills()
        self.hp = self.mhp
        self.mp = self.mmp
        self.tp = 0

    def _init_skills(self):
        cd = self.db.classes[self.class_id]
        for l in cd.get("learnings", []):
            if l["level"] <= self.level:
                self.skills.add(l["skillId"])

    def param(self, pid):
        cd = self.db.classes[self.class_id]
        lvl = max(1, min(self.level, len(cd["params"][pid]) - 1))
        base = cd["params"][pid][lvl]
        for slot, eq_id in enumerate(self.equips):
            if eq_id <= 0:
                continue
            item = self.db.weapons[eq_id] if slot == 0 else self.db.armors[eq_id]
            if item and pid < len(item["params"]):
                base += item["params"][pid]
        return max(1, base)

    @property
    def mhp(self): return self.param(0)
    @property
    def mmp(self): return self.param(1)
    @property
    def atk(self): return self.param(2)
    @property
    def def_(self): return self.param(3)
    @property
    def mat(self): return self.param(4)
    @property
    def mdf(self): return self.param(5)
    @property
    def agi(self): return self.param(6)
    @property
    def luk(self): return self.param(7)

    def as_proxy(self):
        return FormulaProxy({
            "hp": self.hp, "mp": self.mp, "tp": self.tp, "mhp": self.mhp, "mmp": self.mmp,
            "atk": self.atk, "_def": self.def_, "mat": self.mat, "mdf": self.mdf,
            "agi": self.agi, "luk": self.luk, "level": self.level,
        })

    def has_armor(self, armor_id):
        return armor_id in self.equips[1:]

    def next_level_exp(self):
        return self.db.exp_for_level(self.id, self.level + 1)

    def gain_exp(self, amount):
        self.exp += amount
        leveled = False
        while self.level < 99 and self.exp >= self.next_level_exp():
            self.level += 1
            self._init_skills()
            self.hp = self.mhp
            self.mp = self.mmp
            leveled = True
        return leveled

    def change_level(self, delta):
        self.level = max(1, min(99, self.level + delta))
        self._init_skills()
        self.hp = min(self.hp, self.mhp)
        self.mp = min(self.mp, self.mmp)

    def add_state(self, sid):
        self.states.add(sid)
        if sid == 1:
            self.hp = 0

    def remove_state(self, sid):
        self.states.discard(sid)
        if sid == 1 and self.hp <= 0:
            self.hp = 1

    def recover_all(self):
        self.hp = self.mhp
        self.mp = self.mmp
        self.states.clear()

    def to_dict(self):
        return {
            "id": self.id, "name": self.name, "class_id": self.class_id,
            "level": self.level, "exp": self.exp, "hp": self.hp, "mp": self.mp,
            "equips": self.equips, "skills": sorted(self.skills), "states": sorted(self.states),
            "character_name": self.character_name, "character_index": self.character_index,
            "face_name": self.face_name, "face_index": self.face_index,
        }

    def from_dict(self, d):
        self.name = d.get("name", self.name)
        self.class_id = d.get("class_id", self.class_id)
        self.level = d.get("level", self.level)
        self.exp = d.get("exp", self.exp)
        self.equips = d.get("equips", self.equips)
        while len(self.equips) < 5:
            self.equips.append(0)
        self.skills = set(d.get("skills", list(self.skills)))
        self.states = set(d.get("states", []))
        self.character_name = d.get("character_name", self.character_name)
        self.character_index = d.get("character_index", self.character_index)
        self.face_name = d.get("face_name", self.face_name)
        self.face_index = d.get("face_index", self.face_index)
        self.hp = min(self.mhp, d.get("hp", self.mhp))
        self.mp = min(self.mmp, d.get("mp", self.mmp))


class Database:
    def __init__(self, app_dir):
        self.app_dir = app_dir
        def load(name):
            with open(os.path.join(app_dir, "data", name), "r", encoding="utf-8") as f:
                return json.load(f)
        self.system = load("System.json")
        self.actors = load("Actors.json")
        self.classes = load("Classes.json")
        self.skills = load("Skills.json")
        self.items = load("Items.json")
        self.weapons = load("Weapons.json")
        self.armors = load("Armors.json")
        self.enemies = load("Enemies.json")
        self.troops = load("Troops.json")
        self.states = load("States.json")
        self.tilesets = load("Tilesets.json")
        self.common_events = load("CommonEvents.json")
        self.map_infos = load("MapInfos.json")
        self.animations = load("Animations.json")
        self.exp_tables = {}
        csv_path = os.path.join(app_dir, "data", "actor_exp.csv")
        if os.path.isfile(csv_path):
            with open(csv_path, "r", encoding="utf-8") as f:
                rows = list(csv.reader(f))
                for r in rows[1:]:
                    if len(r) >= 2 and r[0].isdigit():
                        lvl = int(r[0])
                        for aid_idx, val in enumerate(r[1:], 1):
                            if val.strip().isdigit():
                                self.exp_tables.setdefault(aid_idx, {})[lvl] = int(val.strip())

    def exp_for_level(self, actor_id, level):
        tbl = self.exp_tables.get(actor_id)
        if tbl and level in tbl:
            return tbl[level]
        return int(30 * (level - 1) * (level - 1))

    def load_map(self, map_id):
        path = os.path.join(self.app_dir, "data", f"Map{map_id:03d}.json")
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)


class MapEventState:
    def __init__(self, data):
        self.id = data["id"]
        self.name = data["name"]
        self.x = data["x"]
        self.y = data["y"]
        self.rx = float(self.x)
        self.ry = float(self.y)
        self.pages = data["pages"]
        self.page = None
        self.page_idx = -1
        self.direction = 2
        self.direction_fix = False
        self.pattern = 1
        self.original_pattern = 1
        self.walk_anime = True
        self.step_anime = False
        self.anim_count = 0.0
        self.stop_count = 0
        self.step_count = 0
        self.erased = False
        self.character_name = ""
        self.character_index = 0
        self.tile_id = 0
        self.priority = 1
        self.through = False
        self.transparent = False
        self.move_speed = 3
        self.move_type = 0
        self.move_freq = 3
        self.move_timer = random.randint(20, 90)
        self.route_list = []
        self.route_repeat = True
        self.route_idx = 0
        self.route_wait = 0
        self.parallel_interp = None

    def refresh_page(self, game):
        if self.erased:
            self.page = None
            return
        found = None
        found_idx = -1
        for idx in range(len(self.pages) - 1, -1, -1):
            if game.check_page_conditions(self.id, self.pages[idx]["conditions"]):
                found = self.pages[idx]
                found_idx = idx
                break
        if found_idx != self.page_idx:
            self.page = found
            self.page_idx = found_idx
            self.parallel_interp = None
            if found:
                img = found["image"]
                self.character_name = img.get("characterName", "")
                self.character_index = img.get("characterIndex", 0)
                self.tile_id = img.get("tileId", 0)
                self.direction = img.get("direction", 2) or 2
                self.direction_fix = found.get("directionFix", False)
                self.walk_anime = found.get("walkAnime", True)
                self.step_anime = found.get("stepAnime", False)
                self.original_pattern = img.get("pattern", 1)
                self.pattern = self.original_pattern
                self.anim_count = 0.0
                self.stop_count = 0
                self.priority = found.get("priorityType", 1)
                self.through = found.get("through", False)
                self.move_speed = found.get("moveSpeed", 3)
                self.move_type = found.get("moveType", 0)
                self.move_freq = found.get("moveFrequency", 3)
                mr = found.get("moveRoute") or {}
                self.route_list = mr.get("list", [])
                self.route_repeat = mr.get("repeat", True)
                self.route_idx = 0
                self.route_wait = 0
                if found["trigger"] == 4:
                    self.parallel_interp = EventInterpreter(game, found["list"], self.id, parallel=True)


class EventInterpreter:
    def __init__(self, game, cmd_list, event_id=0, parallel=False):
        self.game = game
        self.stack = [(cmd_list, 0)]
        self.event_id = event_id
        self.parallel = parallel
        self.wait_frames = 0
        self.waiting_message = False
        self.waiting_choice = False
        self.waiting_number = False
        self.waiting_battle = False
        self.done = False

    def update(self):
        if self.done:
            return
        if self.waiting_message:
            if not self.game.msg_active:
                self.waiting_message = False
            else:
                return
        if self.waiting_choice:
            if not self.game.choice_active:
                self.waiting_choice = False
                self._jump_choice_branch(self.game.last_choice)
            else:
                return
        if self.waiting_number:
            if not self.game.num_input_active:
                self.waiting_number = False
            else:
                return
        if self.waiting_battle:
            if self.game.scene != "battle":
                self.waiting_battle = False
                self._jump_battle_branch(self.game.last_battle_result)
            else:
                return
        if self.wait_frames > 0:
            self.wait_frames -= 1
            return

        steps = 0
        while not self.done and steps < 80:
            steps += 1
            if not self.stack:
                self.done = True
                return
            cmds, idx = self.stack[-1]
            if idx >= len(cmds):
                self.stack.pop()
                continue
            cmd = cmds[idx]
            self.stack[-1] = (cmds, idx + 1)
            if self._exec(cmd["code"], cmd["parameters"], cmd["indent"]):
                return

    def _skip_to_same_indent(self, target_codes, indent):
        cmds, idx = self.stack[-1]
        while idx < len(cmds):
            if cmds[idx]["indent"] == indent and cmds[idx]["code"] in target_codes:
                self.stack[-1] = (cmds, idx + 1)
                return
            idx += 1
        self.stack[-1] = (cmds, idx)

    def _jump_choice_branch(self, choice_idx):
        cmds, idx = self.stack[-1]
        if idx <= 0:
            return
        base_indent = cmds[idx - 1]["indent"]
        while idx < len(cmds):
            c = cmds[idx]
            if c["indent"] == base_indent:
                if c["code"] == 402 and c["parameters"][0] == choice_idx:
                    self.stack[-1] = (cmds, idx + 1)
                    return
                if c["code"] == 403 and choice_idx < 0:
                    self.stack[-1] = (cmds, idx + 1)
                    return
                if c["code"] == 404:
                    self.stack[-1] = (cmds, idx + 1)
                    return
            idx += 1

    def _jump_battle_branch(self, result):
        """result: 0=win(601), 1=escape(602), 2=lose(603), end=604."""
        cmds, idx = self.stack[-1]
        if idx <= 0:
            return
        base_indent = cmds[idx - 1]["indent"]
        # Only jump if the next command at same indent is actually 601/602/603
        if idx >= len(cmds) or cmds[idx]["indent"] != base_indent or cmds[idx]["code"] not in (601, 602, 603):
            return
        target_code = {0: 601, 1: 602, 2: 603}.get(result, 601)
        while idx < len(cmds):
            c = cmds[idx]
            if c["indent"] == base_indent:
                if c["code"] == target_code:
                    self.stack[-1] = (cmds, idx + 1)
                    return
                if c["code"] == 604:
                    self.stack[-1] = (cmds, idx + 1)
                    return
            idx += 1

    def _iterate_actors(self, fixed, param):
        g = self.game
        aid = param if fixed == 0 else g.variables.get(param, 0)
        if aid == 0:
            return [g.actors[a] for a in g.party if a in g.actors]
        if aid in g.actors:
            return [g.actors[aid]]
        return []

    def _exec(self, code, p, indent):
        g = self.game
        if code in (0, 108, 408, 655, 657):
            return False
        elif code == 101:
            face_name = p[0] if len(p) > 0 else ""
            face_idx = p[1] if len(p) > 1 else 0
            bg = p[2] if len(p) > 2 else 0
            pos = p[3] if len(p) > 3 else 2
            speaker = p[4] if len(p) > 4 else ""
            lines = []
            cmds, idx = self.stack[-1]
            while idx < len(cmds) and cmds[idx]["code"] == 401:
                lines.append(g.format_text(cmds[idx]["parameters"][0]))
                idx += 1
            self.stack[-1] = (cmds, idx)
            g.open_message(lines, speaker=g.format_text(speaker), face_name=face_name, face_idx=face_idx, pos=pos, bg=bg)
            self.waiting_message = True
            return True
        elif code == 102:
            choices = [g.format_text(c) for c in p[0]]
            cancel_type = p[1] if len(p) > 1 else -1
            default_type = p[2] if len(p) > 2 else 0
            g.open_choices(choices, cancel_type, default_type)
            self.waiting_choice = True
            return True
        elif code == 103:  # Input Number
            g.open_number_input(p[0], p[1])
            self.waiting_number = True
            return True
        elif code in (402, 403):
            self._skip_to_same_indent({404}, indent)
            return False
        elif code == 404:
            return False
        elif code in (601, 602, 603):
            self._skip_to_same_indent({604}, indent)
            return False
        elif code == 604:
            return False
        elif code == 111:
            if not g.eval_condition(p, self.event_id):
                self._skip_to_same_indent({411, 412}, indent)
            return False
        elif code == 411:
            self._skip_to_same_indent({412}, indent)
            return False
        elif code == 412:
            return False
        elif code == 112:
            return False
        elif code == 413:
            cmds, idx = self.stack[-1]
            j = idx - 2
            while j >= 0:
                if cmds[j]["indent"] == indent and cmds[j]["code"] == 112:
                    self.stack[-1] = (cmds, j + 1)
                    break
                j -= 1
            return True
        elif code == 113:  # Break Loop: find first 413 with indent < current indent (matches rmmz_objects.js)
            cmds, idx = self.stack[-1]
            while idx < len(cmds):
                if cmds[idx]["code"] == 413 and cmds[idx]["indent"] < indent:
                    self.stack[-1] = (cmds, idx + 1)
                    break
                idx += 1
            else:
                self.stack[-1] = (cmds, idx)
            return False
        elif code == 115:
            self.stack.clear()
            self.done = True
            return True
        elif code == 117:
            cid = p[0]
            if 0 < cid < len(g.db.common_events) and g.db.common_events[cid]:
                self.stack.append((g.db.common_events[cid]["list"], 0))
            return False
        elif code == 118:
            return False
        elif code == 119:
            target = p[0]
            cmds, _ = self.stack[-1]
            for j, c in enumerate(cmds):
                if c["code"] == 118 and c["parameters"][0] == target:
                    self.stack[-1] = (cmds, j + 1)
                    break
            return False
        elif code == 121:
            val = (p[2] == 0)
            for sid in range(p[0], p[1] + 1):
                g.switches[sid] = val
            g.refresh_events()
            return False
        elif code == 122:
            op, operand_type = p[2], p[3]
            val = g.eval_var_operand(operand_type, p[4:], self.event_id)
            for vid in range(p[0], p[1] + 1):
                cur = g.variables.get(vid, 0)
                if op == 0: cur = val
                elif op == 1: cur += val
                elif op == 2: cur -= val
                elif op == 3: cur = int(cur * val)
                elif op == 4: cur = int(cur / val) if val else 0
                elif op == 5: cur = int(cur % val) if val else 0
                g.variables[vid] = int(cur)
            g.refresh_events()
            return False
        elif code == 123:
            if self.event_id > 0:
                g.self_switches[(g.map_id, self.event_id, p[0])] = (p[1] == 0)
                g.refresh_events()
            return False
        elif code == 125:
            amt = p[2] if p[1] == 0 else g.variables.get(p[2], 0)
            g.gold = max(0, g.gold + (amt if p[0] == 0 else -amt))
            return False
        elif code == 126:
            amt = p[3] if p[2] == 0 else g.variables.get(p[3], 0)
            g.gain_item("item", p[0], amt if p[1] == 0 else -amt)
            return False
        elif code == 127:
            amt = p[3] if p[2] == 0 else g.variables.get(p[3], 0)
            g.gain_item("weapon", p[0], amt if p[1] == 0 else -amt)
            return False
        elif code == 128:
            amt = p[3] if p[2] == 0 else g.variables.get(p[3], 0)
            g.gain_item("armor", p[0], amt if p[1] == 0 else -amt)
            return False
        elif code == 129:
            aid, op, init = p[0], p[1], p[2]
            if op == 0:
                if init or aid not in g.actors:
                    g.actors[aid] = ActorState(g.db, aid)
                if aid not in g.party:
                    g.party.append(aid)
            else:
                if aid in g.party:
                    g.party.remove(aid)
            return False
        elif code == 132:  # Change Battle BGM
            g.battle_bgm = p[0]
            return False
        elif code == 133:  # Change Victory ME
            g.victory_me = p[0]
            return False
        elif code == 134:  # Change Save Access
            g.save_enabled = (p[0] == 1)
            return False
        elif code == 135:
            g.menu_enabled = (p[0] == 1)
            return False
        elif code == 136:
            g.encounter_enabled = (p[0] == 1)
            return False
        elif code == 137:
            g.save_enabled = (p[0] == 1)
            return False
        elif code == 201:
            if p[0] == 0:
                mid, tx, ty = p[1], p[2], p[3]
            else:
                mid = g.variables.get(p[1], g.map_id)
                tx = g.variables.get(p[2], 0)
                ty = g.variables.get(p[3], 0)
            d = p[4] if len(p) > 4 else 0
            g.transfer_player(mid, tx, ty, d)
            return True
        elif code == 202:  # Set Vehicle Location
            vid = p[0]  # 0=boat, 1=ship, 2=airship
            if p[1] == 0:
                mid, vx, vy = p[2], p[3], p[4]
            else:
                mid = g.variables.get(p[2], g.map_id)
                vx = g.variables.get(p[3], 0)
                vy = g.variables.get(p[4], 0)
            g.vehicles[vid]["map_id"] = mid
            g.vehicles[vid]["x"] = vx
            g.vehicles[vid]["y"] = vy
            return False
        elif code == 203:
            ev = g.get_event(p[0], self.event_id)
            if ev:
                if p[1] == 0:
                    ev.x, ev.y = p[2], p[3]
                elif p[1] == 1:
                    ev.x = g.variables.get(p[2], ev.x)
                    ev.y = g.variables.get(p[3], ev.y)
                ev.rx, ev.ry = float(ev.x), float(ev.y)
            return False
        elif code == 205:
            char = g.get_character(p[0], self.event_id)
            route = p[1]
            if char and route:
                for mc in route.get("list", []):
                    c = mc["code"]
                    if c == 1: g.move_char(char, 2)
                    elif c == 2: g.move_char(char, 4)
                    elif c == 3: g.move_char(char, 6)
                    elif c == 4: g.move_char(char, 8)
                    elif c == 15: self.wait_frames += max(1, mc["parameters"][0] // 2)
                    elif c == 16: char.direction = 2
                    elif c == 17: char.direction = 4
                    elif c == 18: char.direction = 6
                    elif c == 19: char.direction = 8
                    elif c == 29:
                        char.move_speed = mc["parameters"][0]
                        if char is g.player:
                            g.player_move_speed = mc["parameters"][0]
                    elif c == 31: char.walk_anime = True
                    elif c == 32: char.walk_anime = False
                    elif c == 33: char.step_anime = True
                    elif c == 34: char.step_anime = False
                    elif c == 35: char.direction_fix = True
                    elif c == 36: char.direction_fix = False
                    elif c == 37: char.through = True
                    elif c == 38: char.through = False
                    elif c == 39: char.transparent = True
                    elif c == 40: char.transparent = False
                    elif c == 41:
                        char.character_name = mc["parameters"][0]
                        char.character_index = mc["parameters"][1]
                    elif c == 44:
                        g.play_se(mc["parameters"][0])
                char.rx, char.ry = float(char.x), float(char.y)
            return False
        elif code == 206:  # Get On/Off Vehicle
            g.toggle_vehicle()
            return False
        elif code == 211:
            g.player_transparent = (p[0] == 0)
            return False
        elif code == 212:  # Show Animation on map character
            ch = g.get_character(p[0], self.event_id)
            anim_id = p[1] if len(p) > 1 else 1
            if ch:
                g.start_map_animation(anim_id, ch.rx * TILE + TILE // 2, ch.ry * TILE + TILE // 2)
            if len(p) > 2 and p[2]:
                self.wait_frames = 24
                return True
            return False
        elif code == 214:
            if self.event_id in g.events:
                g.events[self.event_id].erased = True
                g.events[self.event_id].page = None
            return False
        elif code == 221:
            g.fade_alpha = 255
            self.wait_frames = 10
            return True
        elif code == 222:
            g.fade_alpha = 0
            self.wait_frames = 6
            return True
        elif code == 224:  # Flash Screen
            col = p[0] if p else [255, 255, 255, 170]
            g.flash_rgba = (int(col[0]), int(col[1]), int(col[2]), int(col[3]))
            g.flash_timer = max(6, int(p[1] // 2)) if len(p) > 1 else 15
            return False
        elif code == 230:
            self.wait_frames = max(1, int(p[0] // 2))
            return True
        elif code == 231:
            pid, name, origin, d_type, x, y, sx, sy, op = p[0], p[1], p[2], p[3], p[4], p[5], p[6], p[7], p[8]
            if d_type != 0:
                x = g.variables.get(x, 0)
                y = g.variables.get(y, 0)
            g.pictures[pid] = {"name": name, "origin": origin, "x": x, "y": y, "sx": sx, "sy": sy, "opacity": op}
            return False
        elif code == 232:
            pid = p[0]
            if pid in g.pictures:
                pic = g.pictures[pid]
                x, y = (p[4], p[5]) if p[3] == 0 else (g.variables.get(p[4], 0), g.variables.get(p[5], 0))
                pic["x"], pic["y"], pic["sx"], pic["sy"], pic["opacity"] = x, y, p[6], p[7], p[8]
            return False
        elif code == 235:
            g.pictures.pop(p[0], None)
            return False
        elif code == 241:
            g.play_bgm(p[0])
            return False
        elif code == 242:
            nat.stop_bgm()
            g.cur_bgm = ""
            return False
        elif code == 243:  # Save BGM
            g.saved_bgm = g.cur_bgm_obj
            return False
        elif code == 244:  # Replay BGM
            if g.saved_bgm:
                g.play_bgm(g.saved_bgm)
            return False
        elif code == 249:
            g.play_me(p[0])
            return False
        elif code == 250:
            g.play_se(p[0])
            return False
        elif code == 283:  # Change Battle Back
            g.battleback1 = p[0]
            g.battleback2 = p[1] if len(p) > 1 else ""
            return False
        elif code == 285:  # Get Location Info
            vid, info_type, d_type, px, py = p[0], p[1], p[2], p[3], p[4]
            if d_type == 1:
                tx, ty = g.variables.get(px, 0), g.variables.get(py, 0)
            elif d_type == 2:
                ch = g.get_character(px, self.event_id)
                tx, ty = (ch.x, ch.y) if ch else (g.player.x, g.player.y)
            else:
                tx, ty = px, py
            g.variables[vid] = g.get_location_info(info_type, tx, ty)
            return False
        elif code == 301:
            tid = p[1] if p[0] == 0 else g.variables.get(p[1], 1)
            can_escape = p[2] if len(p) > 2 else True
            can_lose = p[3] if len(p) > 3 else False
            g.start_battle(tid, can_escape=can_escape, can_lose=can_lose)
            self.waiting_battle = True
            return True
        elif code == 302:
            goods = [p[:4]]
            cmds, idx = self.stack[-1]
            while idx < len(cmds) and cmds[idx]["code"] == 605:
                goods.append(cmds[idx]["parameters"][:4])
                idx += 1
            self.stack[-1] = (cmds, idx)
            shop_key = f"{g.map_id}:{self.event_id}"
            g.open_shop(goods, shop_key=shop_key)
            return True
        elif code == 311:  # Change HP
            val = p[4] if p[3] == 0 else g.variables.get(p[4], 0)
            delta = val if p[2] == 0 else -val
            allow_death = p[5] if len(p) > 5 else False
            for ac in self._iterate_actors(p[0], p[1]):
                ac.hp = max(0 if allow_death else 1, min(ac.mhp, ac.hp + delta))
            return False
        elif code == 312:  # Change MP
            val = p[4] if p[3] == 0 else g.variables.get(p[4], 0)
            delta = val if p[2] == 0 else -val
            for ac in self._iterate_actors(p[0], p[1]):
                ac.mp = max(0, min(ac.mmp, ac.mp + delta))
            return False
        elif code == 313:  # Change State
            for ac in self._iterate_actors(p[0], p[1]):
                if p[2] == 0: ac.add_state(p[3])
                else: ac.remove_state(p[3])
            return False
        elif code == 314:
            for ac in self._iterate_actors(p[0], p[1]):
                ac.recover_all()
            return False
        elif code == 316:  # Change Level
            val = p[4] if p[3] == 0 else g.variables.get(p[4], 0)
            delta = val if p[2] == 0 else -val
            for ac in self._iterate_actors(p[0], p[1]):
                ac.change_level(delta)
            return False
        elif code == 318:  # Change Skill
            for ac in self._iterate_actors(p[0], p[1]):
                if p[2] == 0: ac.skills.add(p[3])
                else: ac.skills.discard(p[3])
            return False
        elif code == 322:  # Change Actor Images
            aid = p[0]
            if aid in g.actors:
                ac = g.actors[aid]
                ac.character_name = p[1]
                ac.character_index = p[2]
                ac.face_name = p[3]
                ac.face_index = p[4]
            return False
        elif code == 323:  # Change Vehicle Image
            vid = p[0]
            if vid in g.vehicles:
                g.vehicles[vid]["character_name"] = p[1]
                g.vehicles[vid]["character_index"] = p[2]
            return False
        elif code == 333:  # Change Enemy State
            if g.battle and 0 <= p[0] < len(g.battle["enemies"]):
                e = g.battle["enemies"][p[0]]
                if p[1] == 0: e["states"].add(p[2])
                else: e["states"].discard(p[2])
            return False
        elif code == 352:
            g.open_save_menu(mode="save")
            return True
        elif code == 353:
            g.transfer_player(g.db.system["startMapId"], g.db.system["startX"], g.db.system["startY"], 2)
            return True
        elif code == 354:
            g.transfer_player(g.db.system["startMapId"], g.db.system["startX"], g.db.system["startY"], 2)
            return True
        elif code == 355:
            g.exec_script(p[0])
            return False
        elif code == 357:
            g.exec_plugin_cmd(p)
            return False
        return False


class SimpleChar:
    def __init__(self, x, y):
        self.x = x
        self.y = y
        self.rx = float(x)
        self.ry = float(y)
        self.direction = 2
        self.direction_fix = False
        self.pattern = 1
        self.original_pattern = 1
        self.walk_anime = True
        self.step_anime = False
        self.anim_count = 0.0
        self.stop_count = 0
        self.step_count = 0
        self.through = False
        self.transparent = False
        self.move_speed = 4
        self.character_name = ""
        self.character_index = 0


class ActiveAnimation:
    """Plays an RPG Maker MV/MZ 2D PNG sprite-sheet animation (Animations.json)."""
    def __init__(self, game, anim_id, x, y, target_enemy_idx=-1):
        self.game = game
        self.x = int(x)
        self.y = int(y)
        self.target_enemy_idx = target_enemy_idx
        self.anim = game.db.animations[anim_id] if (0 < anim_id < len(game.db.animations)) else None
        self.frames = self.anim.get("frames", []) if self.anim else []
        self.timings = {}
        if self.anim:
            for t in self.anim.get("timings", []):
                self.timings.setdefault(t.get("frame", 0), []).append(t)
        self.surf1 = game.assets.get_img("animations", self.anim.get("animation1Name", "")) if self.anim else None
        self.surf2 = game.assets.get_img("animations", self.anim.get("animation2Name", "")) if self.anim else None
        self.frame_idx = 0
        self.sub_tick = 0
        self.frame_rate = 4
        self.done = (not self.frames)
        if not self.done:
            self._trigger_timings(0)

    def _trigger_timings(self, fidx):
        for t in self.timings.get(fidx, []):
            se = t.get("se")
            if se and se.get("name"):
                self.game.play_se(se)
            fc = t.get("flashColor")
            fscope = t.get("flashScope", 0)
            fdur = max(4, t.get("flashDuration", 4) * 2)
            if fc and fscope == 2:
                self.game.flash_rgba = (int(fc[0]), int(fc[1]), int(fc[2]), min(180, int(fc[3])))
                self.game.flash_timer = fdur
            elif fscope == 1 and self.target_enemy_idx >= 0 and self.game.battle:
                if self.target_enemy_idx < len(self.game.battle["enemies"]):
                    self.game.battle["enemies"][self.target_enemy_idx]["hit_timer"] = max(14, fdur)

    def update(self):
        if self.done:
            return
        self.sub_tick += 1
        if self.sub_tick >= self.frame_rate:
            self.sub_tick = 0
            self.frame_idx += 1
            if self.frame_idx >= len(self.frames):
                self.done = True
            else:
                self._trigger_timings(self.frame_idx)

    def draw(self, cam_x=0, cam_y=0):
        if self.done or self.frame_idx >= len(self.frames):
            return
        for cell in self.frames[self.frame_idx]:
            if not cell or len(cell) < 7:
                continue
            pat = int(cell[0])
            if pat < 0:
                continue
            surf = self.surf2 if pat >= 100 else self.surf1
            if not surf:
                continue
            cell_sz = 192
            sx = (pat % 5) * cell_sz
            sy = ((pat % 100) // 5) * cell_sz
            if sx >= surf.width or sy >= surf.height:
                continue
            cx = int(self.x - cam_x + cell[1])
            cy = int(self.y - cam_y + cell[2])
            scale = max(10, int(cell[3])) / 100.0
            dw = max(1, int(cell_sz * scale))
            dh = max(1, int(cell_sz * scale))
            op = max(0, min(255, int(cell[6])))
            nat.blit_scaled(surf, cx - dw // 2, cy - dh // 2, dw, dh, sx, sy, cell_sz, cell_sz, op, 0xFFFFFF)


class ChaosWarriorGame:
    def __init__(self, app_dir, save_dir):
        self.app_dir = app_dir
        self.save_dir = save_dir
        os.makedirs(save_dir, exist_ok=True)
        self.db = Database(app_dir)
        self.assets = AssetManager(app_dir)

        self.switches = {}
        self.variables = {}
        self.self_switches = {}
        self.gold = 0
        self.inventory = {"item": {}, "weapon": {}, "armor": {}}
        self.actors = {}
        self.party = []
        for aid in self.db.system.get("partyMembers", [1]):
            self.actors[aid] = ActorState(self.db, aid)
            self.party.append(aid)

        self.player = SimpleChar(self.db.system["startX"], self.db.system["startY"])
        self.player_transparent = False
        self.player_move_speed = 4
        self.always_dash = False
        self.command_remember = False
        self.menu_enabled = True
        self.save_enabled = True
        self.encounter_enabled = True
        self.steps = 0
        self.next_encounter = 20
        self.crt_enabled = False
        self.bgm_volume = 70
        self.se_volume = 80
        self.battle_log_speed = 40
        self._load_config()

        # Vehicles (0=boat, 1=ship, 2=airship)
        self.vehicles = {}
        for vid, key in ((0, "boat"), (1, "ship"), (2, "airship")):
            vd = self.db.system.get(key, {})
            self.vehicles[vid] = {
                "map_id": vd.get("startMapId", 0), "x": vd.get("startX", 0), "y": vd.get("startY", 0),
                "character_name": vd.get("characterName", ""), "character_index": vd.get("characterIndex", 0),
            }
        self.current_vehicle = -1  # -1 = on foot

        self.battle_bgm = self.db.system.get("battleBgm", {})
        self.victory_me = self.db.system.get("victoryMe", {})
        self.battleback1 = ""
        self.battleback2 = ""
        self.one_time_mode = False
        self.one_time_bought = set()

        self.map_id = 0
        self.map_data = None
        self.tileset_surfs = [None] * 9
        self.tileset_flags = []
        self.events = {}
        self.parallel_ce = {}
        self.pictures = {}
        self.map_anims = []
        self.fade_alpha = 0
        self.flash_rgba = (255, 255, 255, 0)
        self.flash_timer = 0
        self.battle_shake = 0
        self.cur_bgm = ""
        self.cur_bgm_obj = None
        self.saved_bgm = None
        self.anim_tick = 0

        self.main_interp = None
        self.scene = "map"
        self.last_battle_result = 0

        # Message / Choice / Number input UI
        self.msg_active = False
        self.msg_lines = []
        self.msg_speaker = ""
        self.msg_face = (None, 0)
        self.msg_pos = 2
        self.choice_active = False
        self.choices = []
        self.choice_idx = 0
        self.choice_cancel = -1
        self.last_choice = 0
        self.num_input_active = False
        self.num_var_id = 0
        self.num_digits = []
        self.num_cursor = 0

        # Menus / Shop / Battle
        self.menu_idx = 0
        self.menu_sub = None
        self.menu_sub_idx = 0
        self.menu_actor_idx = 0
        self.equip_slot_idx = 0
        self.equip_picking = False
        self.equip_pick_idx = 0
        self.save_mode = "save"
        self.save_idx = 0
        self.shop_goods = []
        self.shop_key = ""
        self.shop_mode = "buy"
        self.shop_idx = 0
        self.battle = None

        self.load_map(self.db.system["startMapId"], self.db.system["startX"], self.db.system["startY"], 2)

    def load_map(self, map_id, x, y, direction=0):
        self.map_id = map_id
        self.map_data = self.db.load_map(map_id)
        self.player.x = x
        self.player.y = y
        self.player.rx = float(x)
        self.player.ry = float(y)
        if direction in (2, 4, 6, 8):
            self.player.direction = direction

        ts = self.db.tilesets[self.map_data["tilesetId"]]
        self.tileset_flags = ts["flags"]
        self.tileset_surfs = [self.assets.get_img("tilesets", n) if n else None for n in ts["tilesetNames"]]

        self.events = {}
        for ed in self.map_data["events"]:
            if ed:
                ev = MapEventState(ed)
                self.events[ev.id] = ev
        self.refresh_events()

        if self.map_data.get("autoplayBgm") and self.map_data.get("bgm", {}).get("name"):
            self.play_bgm(self.map_data["bgm"])
        self.next_encounter = max(5, self.map_data.get("encounterStep", 30))

    def transfer_player(self, map_id, x, y, direction=0):
        if map_id == self.map_id:
            self.player.x = x
            self.player.y = y
            self.player.rx = float(x)
            self.player.ry = float(y)
            if direction in (2, 4, 6, 8):
                self.player.direction = direction
        else:
            self.load_map(map_id, x, y, direction)

    def refresh_events(self):
        for ev in self.events.values():
            ev.refresh_page(self)
        # Manage parallel Common Events (trigger == 2)
        for ce in self.db.common_events:
            if not ce or ce.get("trigger", 0) != 2:
                continue
            cid = ce["id"]
            if self.switches.get(ce["switchId"], False):
                if cid not in self.parallel_ce:
                    self.parallel_ce[cid] = EventInterpreter(self, ce["list"], 0, parallel=True)
            else:
                self.parallel_ce.pop(cid, None)

    def check_page_conditions(self, event_id, c):
        if c.get("switch1Valid") and not self.switches.get(c["switch1Id"], False):
            return False
        if c.get("switch2Valid") and not self.switches.get(c["switch2Id"], False):
            return False
        if c.get("variableValid") and self.variables.get(c["variableId"], 0) < c["variableValue"]:
            return False
        if c.get("selfSwitchValid") and not self.self_switches.get((self.map_id, event_id, c["selfSwitchCh"]), False):
            return False
        if c.get("itemValid") and self.inventory["item"].get(c["itemId"], 0) <= 0:
            return False
        if c.get("actorValid") and c["actorId"] not in self.party:
            return False
        return True

    def format_text(self, s):
        if not s:
            return ""
        s = re.sub(r"\\V\[(\d+)\]", lambda m: str(self.variables.get(int(m.group(1)), 0)), s, flags=re.I)
        s = re.sub(r"\\N\[(\d+)\]", lambda m: self.actors[int(m.group(1))].name if int(m.group(1)) in self.actors else self.db.actors[int(m.group(1))]["name"], s, flags=re.I)
        s = re.sub(r"\\G", self.db.system.get("currencyUnit", "G"), s, flags=re.I)
        return s

    def eval_condition(self, p, event_id):
        ctype = p[0]
        if ctype == 0:
            return self.switches.get(p[1], False) == (p[2] == 0)
        elif ctype == 1:
            a = self.variables.get(p[1], 0)
            b = p[3] if p[2] == 0 else self.variables.get(p[3], 0)
            op = p[4]
            return [a == b, a >= b, a <= b, a > b, a < b, a != b][op]
        elif ctype == 2:
            return self.self_switches.get((self.map_id, event_id, p[1]), False) == (p[2] == 0)
        elif ctype == 4:
            aid, sub = p[1], p[2]
            if sub == 0: return aid in self.party
            if aid in self.actors:
                ac = self.actors[aid]
                if sub == 3: return p[3] in ac.skills
                if sub == 4: return p[3] in ac.equips
                if sub == 5: return p[3] in ac.equips
                if sub == 6: return p[3] in ac.states
        elif ctype == 5:  # Enemy
            if self.battle and 0 <= p[1] < len(self.battle["enemies"]):
                e = self.battle["enemies"][p[1]]
                if p[2] == 0: return e["alive"]
                if p[2] == 1: return p[3] in e["states"]
        elif ctype == 6:
            ch = self.get_character(p[1], event_id)
            return ch is not None and ch.direction == p[2]
        elif ctype == 7:
            return self.gold >= p[1] if p[2] == 0 else (self.gold <= p[1] if p[2] == 1 else self.gold < p[1])
        elif ctype == 8: return self.inventory["item"].get(p[1], 0) > 0
        elif ctype == 9: return self.inventory["weapon"].get(p[1], 0) > 0
        elif ctype == 10: return self.inventory["armor"].get(p[1], 0) > 0
        elif ctype == 11:
            bidx = BTN_NAME_TO_IDX.get(p[1], -1)
            if bidx < 0: return False
            mode = p[2] if len(p) > 2 else 0
            return nat.btnp(bidx, 12, 4) if mode == 1 else nat.btn(bidx)
        elif ctype == 12:  # Script condition
            sc = str(p[1])
            if "isCRTEffectsEnabled" in sc:
                return self.crt_enabled
            m = re.search(r"hasArmor\(\$dataArmors\[(\d+)\]\)", sc)
            if m:
                aid_armor = int(m.group(1))
                return any(self.actors[a].has_armor(aid_armor) for a in self.party if a in self.actors)
        elif ctype == 13:  # Vehicle
            return self.current_vehicle == p[1]
        return False

    def eval_var_operand(self, otype, args, event_id):
        if otype == 0: return args[0]
        if otype == 1: return self.variables.get(args[0], 0)
        if otype == 2: return random.randint(args[0], args[1])
        if otype == 3:
            dtype, p1, p2 = args[0], args[1], args[2]
            if dtype == 0: return self.inventory["item"].get(p1, 0)
            if dtype == 1: return self.inventory["weapon"].get(p1, 0)
            if dtype == 2: return self.inventory["armor"].get(p1, 0)
            if dtype == 3 and p1 in self.actors:
                ac = self.actors[p1]
                return [ac.level, ac.exp, ac.hp, ac.mp, ac.mhp, ac.mmp, ac.atk, ac.def_, ac.mat, ac.mdf, ac.agi, ac.luk][min(p2, 11)]
            if dtype == 5:
                ch = self.get_character(p1, event_id)
                if ch:
                    return [ch.x, ch.y, ch.direction][min(p2, 2)]
            if dtype == 7:
                if p1 == 0: return self.map_id
                if p1 == 1: return len(self.party)
                if p1 == 2: return self.gold
                if p1 == 3: return self.steps
        if otype == 4:  # Script operand
            sc = str(args[0])
            if "Math.random" in sc: return random.random()
            if "bgmVolume" in sc: return self.bgm_volume
            if "bgsVolume" in sc or "seVolume" in sc: return self.se_volume
            if "battleLogSpeed" in sc: return self.battle_log_speed
        return 0

    def get_location_info(self, info_type, x, y):
        mw, mh = self.map_data["width"], self.map_data["height"]
        if x < 0 or y < 0 or x >= mw or y >= mh:
            return 0
        data = self.map_data["data"]
        if info_type == 6:  # Region ID (layer 5)
            idx = 5 * mw * mh + y * mw + x
            return data[idx] if idx < len(data) else 0
        if info_type == 0:  # Terrain Tag
            for layer in (3, 2, 1, 0):
                tid = data[layer * mw * mh + y * mw + x]
                if tid > 0 and tid < len(self.tileset_flags):
                    tag = self.tileset_flags[tid] >> 12
                    if tag > 0:
                        return tag
            return 0
        if 1 <= info_type <= 4:
            return data[(info_type - 1) * mw * mh + y * mw + x]
        return 0

    def exec_script(self, s):
        s = s.strip()
        if "clearPictures" in s:
            self.pictures.clear()
        elif "SceneManager.exit" in s:
            nat.quit()
        elif "SceneManager.push(Scene_Load)" in s:
            self.open_save_menu(mode="load")
        elif "SceneManager.push(Scene_Menu)" in s:
            self.scene = "menu"
            self.menu_idx = 0
            self.menu_sub = None
        elif "setMoveSpeed" in s:
            m = re.search(r"setMoveSpeed\(([\d.]+)\)", s)
            if m:
                self.player_move_speed = float(m.group(1))
        elif "setCRTEffects(true)" in s:
            self.crt_enabled = True
        elif "setCRTEffects(false)" in s:
            self.crt_enabled = False
        elif "alwaysDash = true" in s:
            self.always_dash = True
        elif "alwaysDash = false" in s:
            self.always_dash = False
        elif "commandRemember = true" in s:
            self.command_remember = True
        elif "commandRemember = false" in s:
            self.command_remember = False
        elif "battleLogSpeed" in s:
            m = re.search(r"battleLogSpeed\s*=\s*(\d+)", s)
            if m: self.battle_log_speed = int(m.group(1))
        elif "ConfigManager.save" in s:
            self._save_config()
        elif "bgmVolume" in s and "value(" in s:
            m = re.search(r"value\((\d+)\)", s)
            if m:
                self.bgm_volume = max(0, min(100, self.variables.get(int(m.group(1)), 70)))
                self._refresh_bgm_volume()
        elif ("bgsVolume" in s or "seVolume" in s) and "value(" in s:
            m = re.search(r"value\((\d+)\)", s)
            if m: self.se_volume = max(0, min(100, self.variables.get(int(m.group(1)), 80)))

    def _load_config(self):
        p = os.path.join(self.save_dir, "config.json")
        if not os.path.isfile(p):
            return
        try:
            with open(p, "r", encoding="utf-8") as f:
                c = json.load(f)
            self.always_dash = bool(c.get("always_dash", self.always_dash))
            self.command_remember = bool(c.get("command_remember", self.command_remember))
            self.bgm_volume = int(c.get("bgm_volume", self.bgm_volume))
            self.se_volume = int(c.get("se_volume", self.se_volume))
            self.battle_log_speed = int(c.get("battle_log_speed", self.battle_log_speed))
            self.crt_enabled = bool(c.get("crt_enabled", self.crt_enabled))
        except Exception:
            pass

    def _save_config(self):
        p = os.path.join(self.save_dir, "config.json")
        try:
            with open(p, "w", encoding="utf-8") as f:
                json.dump({
                    "always_dash": self.always_dash,
                    "command_remember": self.command_remember,
                    "bgm_volume": self.bgm_volume,
                    "se_volume": self.se_volume,
                    "battle_log_speed": self.battle_log_speed,
                    "crt_enabled": self.crt_enabled,
                }, f)
        except Exception:
            pass

    def _refresh_bgm_volume(self):
        if self.cur_bgm_obj:
            old = self.cur_bgm
            self.cur_bgm = ""
            self.play_bgm(self.cur_bgm_obj if isinstance(self.cur_bgm_obj, dict) else old)

    def exec_plugin_cmd(self, p):
        if len(p) < 2:
            return
        cmd_name = p[1]
        args = p[3] if len(p) > 3 and isinstance(p[3], dict) else {}
        if cmd_name == "OneTimePurchaseMode":
            self.one_time_mode = str(args.get("enable", "true")).lower() == "true"

    def toggle_vehicle(self):
        if self.current_vehicle >= 0:
            # Disembark onto facing passable tile
            fx = self.player.x + DIR_DX[self.player.direction]
            fy = self.player.y + DIR_DY[self.player.direction]
            if self.is_passable(fx, fy, 10 - self.player.direction):
                self.vehicles[self.current_vehicle]["map_id"] = self.map_id
                self.vehicles[self.current_vehicle]["x"] = self.player.x
                self.vehicles[self.current_vehicle]["y"] = self.player.y
                self.current_vehicle = -1
                self.player.x, self.player.y = fx, fy
                self.player.rx, self.player.ry = float(fx), float(fy)
        else:
            fx = self.player.x + DIR_DX[self.player.direction]
            fy = self.player.y + DIR_DY[self.player.direction]
            for vid, v in self.vehicles.items():
                if v["map_id"] == self.map_id and ((v["x"] == self.player.x and v["y"] == self.player.y) or (v["x"] == fx and v["y"] == fy)):
                    self.current_vehicle = vid
                    self.player.x, self.player.y = v["x"], v["y"]
                    self.player.rx, self.player.ry = float(v["x"]), float(v["y"])
                    break

    def get_event(self, eid, cur_eid):
        return self.events.get(cur_eid if eid == 0 else eid)

    def get_character(self, cid, cur_eid):
        return self.player if cid == -1 else self.get_event(cid, cur_eid)

    def gain_item(self, kind, item_id, amt):
        cur = self.inventory[kind].get(item_id, 0) + amt
        if cur <= 0:
            self.inventory[kind].pop(item_id, None)
        else:
            self.inventory[kind][item_id] = cur

    def play_bgm(self, bgm):
        name = bgm.get("name", "") if isinstance(bgm, dict) else str(bgm)
        if not name:
            nat.stop_bgm()
            self.cur_bgm = ""
            return
        if name == self.cur_bgm:
            return
        p = self.assets.get_audio_path("bgm", name)
        if p:
            vol = ((bgm.get("volume", 60) / 100.0) if isinstance(bgm, dict) else 0.6) * (self.bgm_volume / 100.0)
            nat.play_bgm(p, vol, True)
            self.cur_bgm = name
            self.cur_bgm_obj = bgm

    def play_me(self, me):
        name = me.get("name", "") if isinstance(me, dict) else str(me)
        if not name:
            return
        p = self.assets.get_audio_path("me", name)
        if p:
            vol = ((me.get("volume", 80) / 100.0) if isinstance(me, dict) else 0.8) * (self.bgm_volume / 100.0)
            nat.play_me(p, vol)

    def play_se(self, se, folder="se"):
        name = se.get("name", "") if isinstance(se, dict) else str(se)
        if not name:
            return
        p = self.assets.get_audio_path(folder, name)
        if p:
            vol = ((se.get("volume", 80) / 100.0) if isinstance(se, dict) else 0.8) * (self.se_volume / 100.0)
            nat.play_se(p, vol)

    def open_message(self, lines, speaker="", face_name="", face_idx=0, pos=2, bg=0):
        self.msg_active = True
        self.msg_lines = lines
        self.msg_speaker = speaker
        self.msg_face = (self.assets.get_img("faces", face_name) if face_name else None, face_idx)
        self.msg_pos = pos

    def open_choices(self, choices, cancel_type, default_type):
        self.choice_active = True
        self.choices = choices
        self.choice_idx = max(0, min(default_type, len(choices) - 1)) if choices else 0
        self.choice_cancel = cancel_type

    def open_number_input(self, var_id, max_digits):
        self.num_input_active = True
        self.num_var_id = var_id
        self.num_digits = [0] * max(1, min(8, max_digits))
        self.num_cursor = len(self.num_digits) - 1

    def open_shop(self, goods, shop_key=""):
        self.shop_goods = goods
        self.shop_key = shop_key
        self.shop_mode = "buy"
        self.shop_idx = 0
        self.scene = "shop"

    def open_save_menu(self, mode="save"):
        self.save_mode = mode
        self.save_idx = 0
        self.scene = "saveload"

    def save_game(self, slot):
        data = {
            "map_id": self.map_id, "x": self.player.x, "y": self.player.y, "dir": self.player.direction,
            "gold": self.gold, "steps": self.steps, "party": self.party,
            "switches": {str(k): v for k, v in self.switches.items()},
            "variables": {str(k): v for k, v in self.variables.items()},
            "self_switches": {f"{k[0]}:{k[1]}:{k[2]}": v for k, v in self.self_switches.items()},
            "inventory": self.inventory,
            "actors": {str(k): v.to_dict() for k, v in self.actors.items()},
            "vehicles": {str(k): v for k, v in self.vehicles.items()},
            "current_vehicle": self.current_vehicle,
            "one_time_bought": sorted(self.one_time_bought),
            "battle_bgm": self.battle_bgm, "victory_me": self.victory_me,
            "battleback1": self.battleback1,
        }
        with open(os.path.join(self.save_dir, f"slot{slot}.json"), "w", encoding="utf-8") as f:
            json.dump(data, f)

    def load_game(self, slot):
        path = os.path.join(self.save_dir, f"slot{slot}.json")
        if not os.path.isfile(path):
            return False
        with open(path, "r", encoding="utf-8") as f:
            d = json.load(f)
        self.gold = d.get("gold", 0)
        self.steps = d.get("steps", 0)
        self.party = d.get("party", [1])
        self.switches = {int(k): v for k, v in d.get("switches", {}).items()}
        self.variables = {int(k): v for k, v in d.get("variables", {}).items()}
        self.self_switches = {}
        for k, v in d.get("self_switches", {}).items():
            parts = k.split(":")
            self.self_switches[(int(parts[0]), int(parts[1]), parts[2])] = v
        inv = d.get("inventory", {})
        self.inventory = {kind: {int(k): v for k, v in inv.get(kind, {}).items()} for kind in ("item", "weapon", "armor")}
        self.actors = {}
        for k, ad in d.get("actors", {}).items():
            ac = ActorState(self.db, int(k))
            ac.from_dict(ad)
            self.actors[int(k)] = ac
        for k, vd in d.get("vehicles", {}).items():
            self.vehicles[int(k)] = vd
        self.current_vehicle = d.get("current_vehicle", -1)
        self.one_time_bought = set(d.get("one_time_bought", []))
        self.battle_bgm = d.get("battle_bgm", self.battle_bgm)
        self.victory_me = d.get("victory_me", self.victory_me)
        self.battleback1 = d.get("battleback1", "")
        self.pictures.clear()
        self.main_interp = None
        self.load_map(d["map_id"], d["x"], d["y"], d.get("dir", 2))
        return True

    def is_passable(self, x, y, d):
        mw, mh = self.map_data["width"], self.map_data["height"]
        if x < 0 or y < 0 or x >= mw or y >= mh:
            return False
        if self.current_vehicle == 2:  # Airship flies over everything
            return True
        bit = (1 << (d // 2 - 1)) & 0x0F
        if self.current_vehicle == 0: bit = 0x0200  # Boat
        elif self.current_vehicle == 1: bit = 0x0400  # Ship
        tiles = []
        for ev in self.events.values():
            if ev.page and not ev.through and ev.tile_id > 0 and ev.x == x and ev.y == y:
                tiles.append(ev.tile_id)
        data = self.map_data["data"]
        for layer in (3, 2, 1, 0):
            tid = data[layer * mw * mh + y * mw + x]
            if tid > 0:
                tiles.append(tid)
        for tid in tiles:
            flag = self.tileset_flags[tid] if tid < len(self.tileset_flags) else 0
            if (flag & 0x10) != 0:
                continue
            if (flag & bit) == 0:
                return True
            if (flag & bit) == bit:
                return False
        return False

    def is_damage_floor(self, x, y):
        mw, mh = self.map_data["width"], self.map_data["height"]
        data = self.map_data["data"]
        for layer in (3, 2, 1, 0):
            tid = data[layer * mw * mh + y * mw + x]
            if tid > 0 and tid < len(self.tileset_flags) and (self.tileset_flags[tid] & 0x100):
                return True
        return False

    def can_move_to(self, x, y, d, ignore_events=False):
        nx, ny = x + DIR_DX[d], y + DIR_DY[d]
        if not self.is_passable(x, y, d):
            return False
        if not self.is_passable(nx, ny, 10 - d):
            return False
        if not ignore_events:
            for ev in self.events.values():
                if ev.page and not ev.through and ev.priority == 1 and ev.x == nx and ev.y == ny:
                    return False
        return True

    def move_char(self, char, d):
        if not getattr(char, "direction_fix", False):
            char.direction = d
        nx, ny = char.x + DIR_DX[d], char.y + DIR_DY[d]
        if char.through or self.can_move_to(char.x, char.y, d):
            char.x, char.y = nx, ny
            char.step_count += 1
            return True
        return False

    def start_map_animation(self, anim_id, x, y):
        a = ActiveAnimation(self, anim_id, x, y)
        if not a.done:
            self.map_anims.append(a)

    def _update_char_anim(self, ch, moving, dashing=False):
        real_speed = ch.move_speed + (1.0 if dashing else 0.0)
        wait = max(3.0, (9.0 - real_speed) * 3.0)
        if moving:
            ch.stop_count = 0
            if ch.walk_anime:
                ch.anim_count += 1.5
                if ch.anim_count >= wait:
                    ch.anim_count = 0.0
                    ch.pattern = (ch.pattern + 1) % 4
        else:
            ch.stop_count += 1
            if ch.step_anime:
                ch.anim_count += 1.0
                if ch.anim_count >= wait:
                    ch.anim_count = 0.0
                    ch.pattern = (ch.pattern + 1) % 4
            elif ch.pattern != ch.original_pattern:
                if ch.stop_count > 3:
                    ch.pattern = ch.original_pattern
                    ch.anim_count = 0.0

    def start_battle(self, troop_id, can_escape=True, can_lose=False):
        if troop_id <= 0 or troop_id >= len(self.db.troops) or not self.db.troops[troop_id]:
            return
        troop = self.db.troops[troop_id]
        enemies = []
        for m in troop["members"]:
            ed = self.db.enemies[m["enemyId"]]
            if ed:
                enemies.append({
                    "id": m["enemyId"], "name": ed["name"], "battler": ed["battlerName"],
                    "x": m["x"], "y": m["y"], "hp": ed["params"][0], "mhp": ed["params"][0],
                    "mp": ed["params"][1], "mmp": ed["params"][1],
                    "atk": ed["params"][2], "_def": ed["params"][3], "mat": ed["params"][4],
                    "mdf": ed["params"][5], "agi": ed["params"][6], "luk": ed["params"][7],
                    "exp": ed["exp"], "gold": ed["gold"], "actions": ed.get("actions", []),
                    "dropItems": ed.get("dropItems", []),
                    "states": set(), "alive": True,
                    "hit_timer": 0, "atk_flash": 0, "death_fade": 0,
                })
        bg_name = self.battleback1 or self.map_data.get("battleback1Name", "") or self.db.system.get("battleback1Name", "")
        self.battle = {
            "enemies": enemies, "can_escape": can_escape, "can_lose": can_lose,
            "bg": self.assets.get_img("battlebacks1", bg_name),
            "phase": "cmd", "actor_idx": 0, "cmd_idx": 0, "target_idx": 0,
            "sub_list": [], "sub_idx": 0, "pending_kind": ("attack", None),
            "queue": [], "anim_wait": 0, "active_anims": [],
            "log": [f"{enemies[0]['name']} appeared!" if len(enemies) == 1 else f"{len(enemies)} enemies appeared!"],
            "result": 0,
        }
        if self.battle_bgm and self.battle_bgm.get("name"):
            self.play_bgm(self.battle_bgm)
        self.scene = "battle"

    def update(self):
        self.anim_tick += 1
        if self.flash_timer > 0:
            self.flash_timer -= 1
        if self.scene == "map":
            self._update_map()
        elif self.scene == "menu":
            self._update_menu()
        elif self.scene == "saveload":
            self._update_saveload()
        elif self.scene == "shop":
            self._update_shop()
        elif self.scene == "battle":
            self._update_battle()

    def _update_map_anims_and_npcs(self, allow_autonomous=True):
        # Update map animations (code 212)
        for a in self.map_anims:
            a.update()
        self.map_anims = [a for a in self.map_anims if not a.done]

        # Update ALL NPC animations (stepAnime + walkAnime + calibrated RPGM speed)
        for ev in self.events.values():
            if not ev.page:
                continue
            ev_moving = abs(ev.rx - ev.x) > 0.005 or abs(ev.ry - ev.y) > 0.005
            if ev_moving:
                sp = (2.0 ** ev.move_speed) / 256.0
                ev.rx = ev.x if abs(ev.x - ev.rx) <= sp else ev.rx + math.copysign(sp, ev.x - ev.rx)
                ev.ry = ev.y if abs(ev.y - ev.ry) <= sp else ev.ry + math.copysign(sp, ev.y - ev.ry)
                self._update_char_anim(ev, True, False)
            else:
                self._update_char_anim(ev, False, False)
                if not allow_autonomous or ev.move_type == 0:
                    continue
                if ev.route_wait > 0:
                    ev.route_wait -= 1
                    continue
                stop_thresh = max(0, (5 - ev.move_freq) * 30)
                if ev.stop_count < stop_thresh:
                    continue
                if ev.move_type == 1:
                    ev.stop_count = 0
                    r = random.randint(0, 5)
                    if r < 4:
                        d = (2, 4, 6, 8)[r]
                        nx, ny = ev.x + DIR_DX[d], ev.y + DIR_DY[d]
                        if not (nx == self.player.x and ny == self.player.y) and (ev.through or self.can_move_to(ev.x, ev.y, d)):
                            if not ev.direction_fix: ev.direction = d
                            ev.x, ev.y = nx, ny
                elif ev.move_type == 2:
                    ev.stop_count = 0
                    dx_p, dy_p = self.player.x - ev.x, self.player.y - ev.y
                    dirs = []
                    if abs(dx_p) >= abs(dy_p):
                        if dx_p != 0: dirs.append(6 if dx_p > 0 else 4)
                        if dy_p != 0: dirs.append(2 if dy_p > 0 else 8)
                    else:
                        if dy_p != 0: dirs.append(2 if dy_p > 0 else 8)
                        if dx_p != 0: dirs.append(6 if dx_p > 0 else 4)
                    for d in dirs:
                        nx, ny = ev.x + DIR_DX[d], ev.y + DIR_DY[d]
                        if not (nx == self.player.x and ny == self.player.y) and (ev.through or self.can_move_to(ev.x, ev.y, d)):
                            if not ev.direction_fix: ev.direction = d
                            ev.x, ev.y = nx, ny
                            break
                elif ev.move_type == 3 and ev.route_list:
                    if ev.route_idx >= len(ev.route_list):
                        if ev.route_repeat:
                            ev.route_idx = 0
                        else:
                            continue
                    mc = ev.route_list[ev.route_idx]
                    c = mc.get("code", 0)
                    if c == 0:
                        if ev.route_repeat:
                            ev.route_idx = 0
                        continue
                    ev.stop_count = 0
                    if c in (1, 2, 3, 4):
                        d = {1: 2, 2: 4, 3: 6, 4: 8}[c]
                        nx, ny = ev.x + DIR_DX[d], ev.y + DIR_DY[d]
                        if not (nx == self.player.x and ny == self.player.y) and (ev.through or self.can_move_to(ev.x, ev.y, d)):
                            if not ev.direction_fix: ev.direction = d
                            ev.x, ev.y = nx, ny
                            ev.route_idx += 1
                    elif c == 15:
                        ev.route_wait = mc.get("parameters", [30])[0]
                        ev.route_idx += 1
                    elif c in (16, 17, 18, 19):
                        ev.direction = {16: 2, 17: 4, 18: 6, 19: 8}[c]
                        ev.route_idx += 1
                    else:
                        ev.route_idx += 1

    def _update_map(self):
        if self.num_input_active:
            self._update_map_anims_and_npcs(False)
            if nat.btnp(BTN_LEFT): self.num_cursor = (self.num_cursor - 1) % len(self.num_digits)
            elif nat.btnp(BTN_RIGHT): self.num_cursor = (self.num_cursor + 1) % len(self.num_digits)
            elif nat.btnp(BTN_UP): self.num_digits[self.num_cursor] = (self.num_digits[self.num_cursor] + 1) % 10
            elif nat.btnp(BTN_DOWN): self.num_digits[self.num_cursor] = (self.num_digits[self.num_cursor] - 1) % 10
            elif nat.btnp(BTN_OK):
                val = int("".join(str(d) for d in self.num_digits))
                self.variables[self.num_var_id] = val
                self.num_input_active = False
            elif nat.btnp(BTN_CANCEL):
                self.num_input_active = False
            return

        if self.choice_active:
            self._update_map_anims_and_npcs(False)
            if nat.btnp(BTN_UP): self.choice_idx = (self.choice_idx - 1) % len(self.choices)
            elif nat.btnp(BTN_DOWN): self.choice_idx = (self.choice_idx + 1) % len(self.choices)
            elif nat.btnp(BTN_OK):
                self.last_choice = self.choice_idx
                self.choice_active = False
            elif nat.btnp(BTN_CANCEL) and self.choice_cancel >= 0:
                self.last_choice = self.choice_cancel
                self.choice_active = False
            return

        if self.msg_active:
            self._update_map_anims_and_npcs(False)
            if nat.btnp(BTN_OK) or nat.btnp(BTN_CANCEL):
                self.msg_active = False
            return

        # Run parallel map events
        for ev in list(self.events.values()):
            if ev.parallel_interp:
                ev.parallel_interp.update()
                if ev.parallel_interp.done and ev.page and ev.page["trigger"] == 4:
                    ev.parallel_interp = EventInterpreter(self, ev.page["list"], ev.id, parallel=True)

        # Run parallel Common Events (trigger == 2)
        for cid, interp in list(self.parallel_ce.items()):
            interp.update()
            if interp.done:
                ce = self.db.common_events[cid]
                if self.switches.get(ce["switchId"], False):
                    self.parallel_ce[cid] = EventInterpreter(self, ce["list"], 0, parallel=True)
                else:
                    self.parallel_ce.pop(cid, None)

        # Autorun events
        if not self.main_interp:
            for ev in self.events.values():
                if ev.page and ev.page["trigger"] == 3:
                    self.main_interp = EventInterpreter(self, ev.page["list"], ev.id)
                    break

        event_running = (self.main_interp is not None)
        if self.main_interp:
            self.main_interp.update()
            if self.main_interp.done:
                self.main_interp = None

        self._update_map_anims_and_npcs(not event_running)

        if event_running:
            return

        # Smooth player movement (authentic RPG Maker MZ speed = 2^moveSpeed / 256)
        self.player.move_speed = self.player_move_speed
        dash_btn = nat.btn(BTN_SHIFT) or nat.btn(BTN_CANCEL)
        dashing = (not dash_btn) if self.always_dash else dash_btn
        if self.current_vehicle >= 0:
            dashing = False
        eff_speed = self.player_move_speed + (1.0 if dashing else 0.0)
        spd = min(0.25, (2.0 ** eff_speed) / 256.0)
        moving = abs(self.player.rx - self.player.x) > 0.005 or abs(self.player.ry - self.player.y) > 0.005
        if moving:
            dx = self.player.x - self.player.rx
            dy = self.player.y - self.player.ry
            self.player.rx = self.player.x if abs(dx) <= spd else self.player.rx + math.copysign(spd, dx)
            self.player.ry = self.player.y if abs(dy) <= spd else self.player.ry + math.copysign(spd, dy)
            self._update_char_anim(self.player, True, dashing)
            if abs(self.player.rx - self.player.x) <= 0.005 and abs(self.player.ry - self.player.y) <= 0.005:
                self.player.rx, self.player.ry = float(self.player.x), float(self.player.y)
                self._on_player_step_complete()
                if self.scene != "map" or self.main_interp:
                    return
            else:
                return
        else:
            self._update_char_anim(self.player, False, False)

        if self.menu_enabled and nat.btnp(BTN_MENU):
            self.scene = "menu"
            self.menu_idx = 0
            self.menu_sub = None
            return

        if nat.btnp(BTN_OK):
            if self._try_trigger_action():
                return

        move_dir = 0
        if nat.btn(BTN_UP): move_dir = 8
        elif nat.btn(BTN_DOWN): move_dir = 2
        elif nat.btn(BTN_LEFT): move_dir = 4
        elif nat.btn(BTN_RIGHT): move_dir = 6

        if move_dir:
            self.player.direction = move_dir
            nx, ny = self.player.x + DIR_DX[move_dir], self.player.y + DIR_DY[move_dir]
            for ev in self.events.values():
                if ev.page and ev.x == nx and ev.y == ny and ev.page["trigger"] in (1, 2) and ev.priority == 1:
                    self.main_interp = EventInterpreter(self, ev.page["list"], ev.id)
                    return
            if self.can_move_to(self.player.x, self.player.y, move_dir):
                self.player.x, self.player.y = nx, ny
                self.steps += 1

    def _on_player_step_complete(self):
        # Damage floor check
        if self.current_vehicle < 0 and self.is_damage_floor(self.player.x, self.player.y):
            for aid in self.party:
                ac = self.actors[aid]
                if ac.hp > 1:
                    ac.hp = max(1, ac.hp - 10)
            self.flash_rgba = (255, 40, 40, 120)
            self.flash_timer = 10

        for ev in self.events.values():
            if ev.page and ev.x == self.player.x and ev.y == self.player.y and ev.page["trigger"] in (1, 2):
                self.main_interp = EventInterpreter(self, ev.page["list"], ev.id)
                return

        enc_list = self.map_data.get("encounterList", [])
        if self.encounter_enabled and enc_list and self.current_vehicle != 2:
            self.next_encounter -= 1
            if self.next_encounter <= 0:
                self.next_encounter = random.randint(12, max(15, self.map_data.get("encounterStep", 30)))
                reg = self.get_location_info(6, self.player.x, self.player.y)
                cands = [e for e in enc_list if not e.get("regionSet") or reg in e["regionSet"]]
                if cands:
                    e = random.choice(cands)
                    self.start_battle(e["troopId"], can_escape=True)

    def _try_trigger_action(self):
        fx = self.player.x + DIR_DX[self.player.direction]
        fy = self.player.y + DIR_DY[self.player.direction]
        for (tx, ty) in ((self.player.x, self.player.y), (fx, fy)):
            for ev in self.events.values():
                if ev.page and ev.x == tx and ev.y == ty and ev.page["trigger"] == 0:
                    self.main_interp = EventInterpreter(self, ev.page["list"], ev.id)
                    return True
        # Check vehicle boarding/disembarking on OK
        if self.current_vehicle >= 0:
            self.toggle_vehicle()
            return True
        for vid, v in self.vehicles.items():
            if v["map_id"] == self.map_id and ((v["x"] == fx and v["y"] == fy) or (v["x"] == self.player.x and v["y"] == self.player.y)):
                self.toggle_vehicle()
                return True
        return False

    def _get_owned_equips_for_slot(self, slot_idx):
        res = [(0, "(Unequip)")]
        if slot_idx == 0:
            for wid, cnt in self.inventory["weapon"].items():
                if cnt > 0 and wid < len(self.db.weapons) and self.db.weapons[wid]:
                    res.append((wid, f"{self.db.weapons[wid]['name']} x{cnt}"))
        else:
            etype = slot_idx + 1  # RPG Maker MZ: etypeId 2=Shield, 3=Head, 4=Body, 5=Accessory
            for aid, cnt in self.inventory["armor"].items():
                if cnt > 0 and aid < len(self.db.armors) and self.db.armors[aid]:
                    if self.db.armors[aid].get("etypeId") == etype:
                        res.append((aid, f"{self.db.armors[aid]['name']} x{cnt}"))
        return res

    def _update_menu(self):
        opts = ["Items", "Skills", "Equip", "Status", "Options", "Save", "Load", "Quit"]
        if self.menu_sub is None:
            if nat.btnp(BTN_UP): self.menu_idx = (self.menu_idx - 1) % len(opts)
            elif nat.btnp(BTN_DOWN): self.menu_idx = (self.menu_idx + 1) % len(opts)
            elif nat.btnp(BTN_CANCEL) or nat.btnp(BTN_MENU): self.scene = "map"
            elif nat.btnp(BTN_OK):
                sel = opts[self.menu_idx]
                if sel == "Save":
                    if self.save_enabled: self.open_save_menu("save")
                elif sel == "Load": self.open_save_menu("load")
                elif sel == "Quit": nat.quit()
                else:
                    self.menu_sub = sel
                    self.menu_sub_idx = 0
                    self.menu_actor_idx = 0
                    self.equip_slot_idx = 0
                    self.equip_picking = False
        else:
            if self.menu_sub == "Options":
                opt_count = 6
                if nat.btnp(BTN_CANCEL):
                    self._save_config()
                    self.menu_sub = None
                elif nat.btnp(BTN_UP): self.menu_sub_idx = (self.menu_sub_idx - 1) % opt_count
                elif nat.btnp(BTN_DOWN): self.menu_sub_idx = (self.menu_sub_idx + 1) % opt_count
                elif nat.btnp(BTN_LEFT) or nat.btnp(BTN_RIGHT) or nat.btnp(BTN_OK):
                    delta = -1 if nat.btnp(BTN_LEFT) else 1
                    idx = self.menu_sub_idx
                    if idx == 0: self.always_dash = not self.always_dash
                    elif idx == 1:
                        self.bgm_volume = max(0, min(100, self.bgm_volume + delta * 10))
                        self._refresh_bgm_volume()
                    elif idx == 2:
                        self.se_volume = max(0, min(100, self.se_volume + delta * 10))
                    elif idx == 3:
                        spds = [20, 40, 60]
                        cur = spds.index(self.battle_log_speed) if self.battle_log_speed in spds else 1
                        self.battle_log_speed = spds[(cur + delta) % 3]
                    elif idx == 4: self.command_remember = not self.command_remember
                    elif idx == 5: self.crt_enabled = not self.crt_enabled
                    self._save_config()
                return
            if self.menu_sub == "Equip":
                if not self.party:
                    self.menu_sub = None
                    return
                ac = self.actors[self.party[self.menu_actor_idx % len(self.party)]]
                if not self.equip_picking:
                    if nat.btnp(BTN_CANCEL): self.menu_sub = None
                    elif nat.btnp(BTN_PAGEUP) or nat.btnp(BTN_LEFT): self.menu_actor_idx = (self.menu_actor_idx - 1) % len(self.party)
                    elif nat.btnp(BTN_PAGEDOWN) or nat.btnp(BTN_RIGHT): self.menu_actor_idx = (self.menu_actor_idx + 1) % len(self.party)
                    elif nat.btnp(BTN_UP): self.equip_slot_idx = (self.equip_slot_idx - 1) % 5
                    elif nat.btnp(BTN_DOWN): self.equip_slot_idx = (self.equip_slot_idx + 1) % 5
                    elif nat.btnp(BTN_OK):
                        self.equip_picking = True
                        self.equip_pick_idx = 0
                else:
                    cands = self._get_owned_equips_for_slot(self.equip_slot_idx)
                    if nat.btnp(BTN_CANCEL): self.equip_picking = False
                    elif nat.btnp(BTN_UP): self.equip_pick_idx = (self.equip_pick_idx - 1) % len(cands)
                    elif nat.btnp(BTN_DOWN): self.equip_pick_idx = (self.equip_pick_idx + 1) % len(cands)
                    elif nat.btnp(BTN_OK):
                        new_id = cands[self.equip_pick_idx][0]
                        kind = "weapon" if self.equip_slot_idx == 0 else "armor"
                        old_id = ac.equips[self.equip_slot_idx]
                        if old_id > 0:
                            self.gain_item(kind, old_id, 1)
                        if new_id > 0:
                            self.gain_item(kind, new_id, -1)
                        ac.equips[self.equip_slot_idx] = new_id
                        ac.hp = min(ac.hp, ac.mhp)
                        ac.mp = min(ac.mp, ac.mmp)
                        self.equip_picking = False
                return

            if nat.btnp(BTN_CANCEL):
                self.menu_sub = None
                return

            if self.menu_sub == "Items":
                items = [(iid, cnt) for iid, cnt in self.inventory["item"].items() if cnt > 0]
                if items:
                    if nat.btnp(BTN_UP): self.menu_sub_idx = (self.menu_sub_idx - 1) % len(items)
                    elif nat.btnp(BTN_DOWN): self.menu_sub_idx = (self.menu_sub_idx + 1) % len(items)
                    elif nat.btnp(BTN_OK):
                        iid, _ = items[self.menu_sub_idx]
                        it = self.db.items[iid]
                        if it and self.party:
                            ac = self.actors[self.party[0]]
                            for eff in it.get("effects", []):
                                if eff["code"] == 11: ac.hp = min(ac.mhp, ac.hp + int(eff["value2"] + ac.mhp * eff["value1"]))
                                elif eff["code"] == 12: ac.mp = min(ac.mmp, ac.mp + int(eff["value2"] + ac.mmp * eff["value1"]))
                                elif eff["code"] == 22: ac.remove_state(eff["dataId"])
                            if it.get("consumable", True):
                                self.gain_item("item", iid, -1)
                                self.menu_sub_idx = max(0, min(self.menu_sub_idx, len(self.inventory["item"]) - 1))
            elif self.menu_sub == "Skills" and self.party:
                if nat.btnp(BTN_LEFT) or nat.btnp(BTN_PAGEUP): self.menu_actor_idx = (self.menu_actor_idx - 1) % len(self.party)
                elif nat.btnp(BTN_RIGHT) or nat.btnp(BTN_PAGEDOWN): self.menu_actor_idx = (self.menu_actor_idx + 1) % len(self.party)
                ac = self.actors[self.party[self.menu_actor_idx % len(self.party)]]
                sks = [self.db.skills[sid] for sid in sorted(ac.skills) if sid < len(self.db.skills) and self.db.skills[sid] and self.db.skills[sid].get("occasion", 0) in (0, 2)]
                if sks:
                    if nat.btnp(BTN_UP): self.menu_sub_idx = (self.menu_sub_idx - 1) % len(sks)
                    elif nat.btnp(BTN_DOWN): self.menu_sub_idx = (self.menu_sub_idx + 1) % len(sks)
                    elif nat.btnp(BTN_OK):
                        sk = sks[self.menu_sub_idx % len(sks)]
                        if ac.mp >= sk.get("mpCost", 0):
                            ac.mp -= sk.get("mpCost", 0)
                            if sk["damage"]["type"] == 3:  # HP Recover
                                val = abs(eval_damage_formula(sk["damage"]["formula"], ac.as_proxy(), ac.as_proxy(), self.variables))
                                for aid in self.party:
                                    self.actors[aid].hp = min(self.actors[aid].mhp, self.actors[aid].hp + val)

    def _update_saveload(self):
        if nat.btnp(BTN_UP): self.save_idx = (self.save_idx - 1) % 6
        elif nat.btnp(BTN_DOWN): self.save_idx = (self.save_idx + 1) % 6
        elif nat.btnp(BTN_CANCEL): self.scene = "map"
        elif nat.btnp(BTN_OK):
            if self.save_mode == "save":
                self.save_game(self.save_idx + 1)
                self.scene = "map"
            else:
                if self.load_game(self.save_idx + 1):
                    self.scene = "map"

    def _update_shop(self):
        if nat.btnp(BTN_CANCEL):
            self.scene = "map"
            return
        if nat.btnp(BTN_LEFT) or nat.btnp(BTN_RIGHT):
            self.shop_mode = "sell" if self.shop_mode == "buy" else "buy"
            self.shop_idx = 0
            return
        if self.shop_mode == "buy":
            avail = []
            for idx, g in enumerate(self.shop_goods):
                key = f"{self.shop_key}:{idx}"
                if self.one_time_mode and key in self.one_time_bought:
                    continue
                avail.append((idx, g))
            if not avail:
                return
            if nat.btnp(BTN_UP): self.shop_idx = (self.shop_idx - 1) % len(avail)
            elif nat.btnp(BTN_DOWN): self.shop_idx = (self.shop_idx + 1) % len(avail)
            elif nat.btnp(BTN_OK):
                orig_idx, g = avail[self.shop_idx % len(avail)]
                gtype, gid, custom_price, price_val = g
                tbl = [self.db.items, self.db.weapons, self.db.armors][gtype]
                kind = ["item", "weapon", "armor"][gtype]
                obj = tbl[gid]
                price = price_val if custom_price else obj["price"]
                if self.gold >= price:
                    self.gold -= price
                    self.gain_item(kind, gid, 1)
                    if self.one_time_mode:
                        self.one_time_bought.add(f"{self.shop_key}:{orig_idx}")
        else:
            sellable = []
            for kind, tbl in (("item", self.db.items), ("weapon", self.db.weapons), ("armor", self.db.armors)):
                for gid, cnt in self.inventory[kind].items():
                    if cnt > 0 and gid < len(tbl) and tbl[gid] and tbl[gid]["price"] > 0:
                        sellable.append((kind, gid, tbl[gid], cnt))
            if not sellable:
                return
            if nat.btnp(BTN_UP): self.shop_idx = (self.shop_idx - 1) % len(sellable)
            elif nat.btnp(BTN_DOWN): self.shop_idx = (self.shop_idx + 1) % len(sellable)
            elif nat.btnp(BTN_OK):
                kind, gid, obj, _ = sellable[self.shop_idx % len(sellable)]
                self.gold += obj["price"] // 2
                self.gain_item(kind, gid, -1)

    def _enemy_screen_pos(self, e):
        surf = self.assets.get_img("enemies", e["battler"])
        sw = surf.width if surf else 64
        sh = surf.height if surf else 64
        vx = int(288 + (e["x"] / float(CW_W)) * 504)
        vy = int(340 + (e["y"] - 436) * 0.6)
        ex = max(284, min(CW_W - sw - 12, vx - sw // 2))
        ey = max(96, min(410 - sh, vy - sh))
        return ex + sw // 2, ey + sh // 2

    def _resolve_anim_id(self, action_obj, actor=None):
        aid = action_obj.get("animationId", 0) if action_obj else 0
        if aid < 0 and actor is not None:
            wid = actor.equips[0] if actor.equips else 0
            if wid > 0 and wid < len(self.db.weapons) and self.db.weapons[wid]:
                aid = self.db.weapons[wid].get("animationId", 6)
            else:
                aid = 6
        return aid if aid > 0 else 1

    def _update_battle(self):
        b = self.battle
        if self.battle_shake > 0:
            self.battle_shake -= 1
        for e in b["enemies"]:
            if e["hit_timer"] > 0: e["hit_timer"] -= 1
            if e["atk_flash"] > 0: e["atk_flash"] -= 1
            if e["death_fade"] > 0: e["death_fade"] -= 1
        for a in b["active_anims"]:
            a.update()
        b["active_anims"] = [a for a in b["active_anims"] if not a.done]

        if b["phase"] == "anim":
            if b["active_anims"] or b["anim_wait"] > 0:
                if b["anim_wait"] > 0:
                    b["anim_wait"] -= 1
                return
            if b["queue"]:
                step_fn = b["queue"].pop(0)
                step_fn()
                return
            if b["phase"] == "anim":
                b["phase"] = "cmd"
            return

        if b["phase"] == "end":
            if nat.btnp(BTN_OK) or nat.btnp(BTN_CANCEL):
                self.last_battle_result = b["result"]
                self.scene = "map"
                if self.map_data.get("autoplayBgm") and self.map_data.get("bgm", {}).get("name"):
                    self.play_bgm(self.map_data["bgm"])
            return

        if b["phase"] == "cmd":
            cmds = ["Attack", "Skill", "Item", "Guard", "Escape"]
            if nat.btnp(BTN_UP): b["cmd_idx"] = (b["cmd_idx"] - 1) % len(cmds)
            elif nat.btnp(BTN_DOWN): b["cmd_idx"] = (b["cmd_idx"] + 1) % len(cmds)
            elif nat.btnp(BTN_OK):
                sel = cmds[b["cmd_idx"]]
                if sel == "Escape":
                    if b["can_escape"] and random.random() < 0.75:
                        b["log"] = ["Escaped safely!"]
                        b["result"] = 1
                        b["phase"] = "end"
                    else:
                        b["log"] = ["Failed to escape!"]
                        self._execute_battle_turn(("guard", None, 0))
                elif sel == "Attack":
                    alive = [i for i, e in enumerate(b["enemies"]) if e["alive"]]
                    b["target_idx"] = alive[0] if alive else 0
                    b["phase"] = "target"
                    b["pending_kind"] = ("attack", None)
                elif sel == "Skill":
                    ac = self.actors[self.party[0]]
                    sks = [self.db.skills[sid] for sid in sorted(ac.skills) if sid < len(self.db.skills) and self.db.skills[sid] and self.db.skills[sid].get("occasion", 0) in (0, 1)]
                    if sks:
                        b["sub_list"] = sks
                        b["sub_idx"] = 0
                        b["phase"] = "skill"
                elif sel == "Item":
                    its = [(self.db.items[iid], cnt) for iid, cnt in self.inventory["item"].items() if cnt > 0 and iid < len(self.db.items) and self.db.items[iid]]
                    if its:
                        b["sub_list"] = its
                        b["sub_idx"] = 0
                        b["phase"] = "item"
                elif sel == "Guard":
                    self._execute_battle_turn(("guard", None, 0))

        elif b["phase"] == "skill":
            if nat.btnp(BTN_CANCEL): b["phase"] = "cmd"
            elif nat.btnp(BTN_UP): b["sub_idx"] = (b["sub_idx"] - 1) % len(b["sub_list"])
            elif nat.btnp(BTN_DOWN): b["sub_idx"] = (b["sub_idx"] + 1) % len(b["sub_list"])
            elif nat.btnp(BTN_OK):
                sk = b["sub_list"][b["sub_idx"]]
                ac = self.actors[self.party[0]]
                if ac.mp >= sk.get("mpCost", 0):
                    if sk["scope"] in (1,):
                        alive = [i for i, e in enumerate(b["enemies"]) if e["alive"]]
                        b["target_idx"] = alive[0] if alive else 0
                        b["pending_kind"] = ("skill", sk)
                        b["phase"] = "target"
                    else:
                        self._execute_battle_turn(("skill", sk, 0))

        elif b["phase"] == "item":
            if nat.btnp(BTN_CANCEL): b["phase"] = "cmd"
            elif nat.btnp(BTN_UP): b["sub_idx"] = (b["sub_idx"] - 1) % len(b["sub_list"])
            elif nat.btnp(BTN_DOWN): b["sub_idx"] = (b["sub_idx"] + 1) % len(b["sub_list"])
            elif nat.btnp(BTN_OK):
                it, _ = b["sub_list"][b["sub_idx"]]
                self._execute_battle_turn(("item", it, 0))

        elif b["phase"] == "target":
            alive = [i for i, e in enumerate(b["enemies"]) if e["alive"]]
            if not alive:
                b["phase"] = "cmd"
                return
            pos = alive.index(b["target_idx"]) if b["target_idx"] in alive else 0
            if nat.btnp(BTN_CANCEL): b["phase"] = "cmd"
            elif nat.btnp(BTN_LEFT) or nat.btnp(BTN_UP): b["target_idx"] = alive[(pos - 1) % len(alive)]
            elif nat.btnp(BTN_RIGHT) or nat.btnp(BTN_DOWN): b["target_idx"] = alive[(pos + 1) % len(alive)]
            elif nat.btnp(BTN_OK):
                kind, obj = b["pending_kind"]
                self._execute_battle_turn((kind, obj, b["target_idx"]))

    def _apply_skill_or_item(self, user_proxy, user_name, action_obj, targets_enemies, targets_allies, log):
        dmg_info = action_obj.get("damage", {})
        dtype = dmg_info.get("type", 0)
        formula = dmg_info.get("formula", "")
        var_pct = dmg_info.get("variance", 20) / 100.0
        if dtype in (1, 2, 5, 6):  # Damage to enemies
            for e in targets_enemies:
                if not e["alive"]:
                    continue
                val = eval_damage_formula(formula, user_proxy, FormulaProxy(e), self.variables)
                val = max(1, int(val * random.uniform(1.0 - var_pct, 1.0 + var_pct)))
                if dtype in (1, 5):
                    e["hp"] = max(0, e["hp"] - val)
                    log.append(f"{user_name} uses {action_obj['name']}! {val} dmg to {e['name']}!")
                    if e["hp"] <= 0:
                        e["alive"] = False
                        log.append(f"{e['name']} defeated!")
        elif dtype in (3, 4):  # Recover allies
            for ac in targets_allies:
                val = abs(eval_damage_formula(formula, user_proxy, ac.as_proxy(), self.variables))
                if dtype == 3:
                    ac.hp = min(ac.mhp, ac.hp + val)
                    log.append(f"{ac.name} recovers {val} HP!")
                else:
                    ac.mp = min(ac.mmp, ac.mp + val)
                    log.append(f"{ac.name} recovers {val} MP!")
        for eff in action_obj.get("effects", []):
            if eff["code"] == 11:
                for ac in targets_allies:
                    ac.hp = min(ac.mhp, ac.hp + int(eff["value2"] + ac.mhp * eff["value1"]))
            elif eff["code"] == 12:
                for ac in targets_allies:
                    ac.mp = min(ac.mmp, ac.mp + int(eff["value2"] + ac.mmp * eff["value1"]))
            elif eff["code"] == 21 and random.random() < eff.get("value1", 1.0):
                for e in targets_enemies:
                    if e["alive"]: e["states"].add(eff["dataId"])
            elif eff["code"] == 22:
                for ac in targets_allies: ac.remove_state(eff["dataId"])

    def _execute_battle_turn(self, player_action):
        b = self.battle
        kind, obj, tidx = player_action
        b["log"] = []
        b["queue"] = []
        b["phase"] = "anim"
        guarding = (kind == "guard")
        pace = max(14, int(self.battle_log_speed * 0.65))

        def check_victory():
            if any(e["alive"] for e in b["enemies"]):
                return False
            exp = sum(e["exp"] for e in b["enemies"])
            gold = sum(e["gold"] for e in b["enemies"])
            self.gold += gold
            b["log"].append(f"Victory! +{exp} EXP, +{gold}G")
            for e in b["enemies"]:
                for dr in e.get("dropItems", []):
                    if dr["kind"] > 0 and dr["denominator"] > 0 and random.randint(1, dr["denominator"]) == 1:
                        kname = {1: "item", 2: "weapon", 3: "armor"}[dr["kind"]]
                        self.gain_item(kname, dr["dataId"], 1)
            for aid in self.party:
                if self.actors[aid].gain_exp(exp):
                    b["log"].append(f"{self.actors[aid].name} reached LV {self.actors[aid].level}!")
            if self.victory_me and self.victory_me.get("name"):
                self.play_me(self.victory_me)
            b["result"] = 0
            b["phase"] = "end"
            b["queue"].clear()
            return True

        # Queue each party member's action sequentially with real sprite animations
        for p_idx, aid in enumerate(self.party):
            def make_party_step(p_idx=p_idx, aid=aid):
                def step():
                    if b["phase"] == "end":
                        return
                    ac = self.actors[aid]
                    if ac.hp <= 0:
                        return
                    t_i = tidx if (0 <= tidx < len(b["enemies"]) and b["enemies"][tidx]["alive"]) else next((i for i, e in enumerate(b["enemies"]) if e["alive"]), -1)
                    if t_i < 0:
                        check_victory()
                        return
                    target_e = b["enemies"][t_i]
                    if p_idx == 0 and kind == "guard":
                        b["log"].append(f"{ac.name} defends!")
                        b["anim_wait"] = pace
                    elif p_idx == 0 and kind == "skill" and obj:
                        ac.mp = max(0, ac.mp - obj.get("mpCost", 0))
                        scope = obj.get("scope", 1)
                        t_en_idx = [i for i, e in enumerate(b["enemies"]) if e["alive"]] if scope in (2, 3, 4, 5, 6) else [t_i]
                        t_en = [b["enemies"][i] for i in t_en_idx]
                        t_al = [self.actors[a] for a in self.party] if scope in (8, 10, 13) else [ac]
                        anim_id = self._resolve_anim_id(obj, ac)
                        if obj["damage"]["type"] in (1, 2, 5, 6):
                            for ei in t_en_idx:
                                cx, cy = self._enemy_screen_pos(b["enemies"][ei])
                                b["active_anims"].append(ActiveAnimation(self, anim_id, cx, cy, ei))
                                b["enemies"][ei]["hit_timer"] = 16
                        else:
                            b["active_anims"].append(ActiveAnimation(self, anim_id, CW_W // 2, CW_H - 120, -1))
                        self._apply_skill_or_item(ac.as_proxy(), ac.name, obj, t_en, t_al, b["log"])
                        for e in t_en:
                            if not e["alive"]: e["death_fade"] = 16
                        b["anim_wait"] = pace
                    elif p_idx == 0 and kind == "item" and obj:
                        if obj.get("consumable", True):
                            self.gain_item("item", obj["id"], -1)
                        anim_id = self._resolve_anim_id(obj, ac)
                        b["active_anims"].append(ActiveAnimation(self, anim_id, CW_W // 2, CW_H - 120, -1))
                        self._apply_skill_or_item(ac.as_proxy(), ac.name, obj, [target_e], [self.actors[a] for a in self.party], b["log"])
                        b["anim_wait"] = pace
                    else:
                        atk_skill = self.db.skills[1] if len(self.db.skills) > 1 and self.db.skills[1] else {"name": "Attack", "animationId": -1, "damage": {"type": 1, "formula": "a.atk * 4 - b.def * 2", "variance": 15}}
                        anim_id = self._resolve_anim_id(atk_skill, ac)
                        cx, cy = self._enemy_screen_pos(target_e)
                        b["active_anims"].append(ActiveAnimation(self, anim_id, cx, cy, t_i))
                        target_e["hit_timer"] = 16
                        self._apply_skill_or_item(ac.as_proxy(), ac.name, atk_skill, [target_e], [ac], b["log"])
                        if not target_e["alive"]: target_e["death_fade"] = 16
                        b["anim_wait"] = pace
                    check_victory()
                return step
            b["queue"].append(make_party_step())

        # Queue each enemy's action sequentially with telegraph flash + screen shake
        for e_idx in range(len(b["enemies"])):
            def make_enemy_step(e_idx=e_idx):
                def step():
                    if b["phase"] == "end":
                        return
                    e = b["enemies"][e_idx]
                    if not e["alive"]:
                        return
                    living = [self.actors[aid] for aid in self.party if self.actors[aid].hp > 0]
                    if not living:
                        return
                    ac = random.choice(living)
                    acts = e.get("actions", [])
                    sid = random.choice(acts)["skillId"] if acts else 1
                    sk = self.db.skills[sid] if 0 < sid < len(self.db.skills) and self.db.skills[sid] else None
                    e["atk_flash"] = 14
                    self.battle_shake = 10
                    self.flash_rgba = (255, 60, 60, 110)
                    self.flash_timer = 10
                    if sk and sk["damage"]["type"] in (1, 5):
                        anim_id = self._resolve_anim_id(sk)
                        b["active_anims"].append(ActiveAnimation(self, anim_id, 540, 260, -1))
                        dmg = eval_damage_formula(sk["damage"]["formula"], FormulaProxy(e), ac.as_proxy(), self.variables)
                        dmg = max(1, int(dmg * random.uniform(0.85, 1.15)))
                        if guarding: dmg = max(1, dmg // 2)
                        ac.hp = max(0, ac.hp - dmg)
                        b["log"].append(f"{e['name']} uses {sk['name']}! {dmg} dmg to {ac.name}!")
                    else:
                        b["active_anims"].append(ActiveAnimation(self, 1, 540, 260, -1))
                        dmg = max(1, int((e["atk"] * 4 - ac.def_ * 2) * random.uniform(0.85, 1.15)))
                        if guarding: dmg = max(1, dmg // 2)
                        ac.hp = max(0, ac.hp - dmg)
                        b["log"].append(f"{e['name']} hits {ac.name} for {dmg}!")
                    b["anim_wait"] = pace
                    if not any(self.actors[aid].hp > 0 for aid in self.party):
                        b["log"].append("Party defeated...")
                        b["result"] = 2
                        if not b["can_lose"]:
                            for aid in self.party:
                                self.actors[aid].recover_all()
                        b["phase"] = "end"
                        b["queue"].clear()
                return step
            b["queue"].append(make_enemy_step())

    def draw(self):
        nat.clear(0, 0, 0)
        if self.scene == "battle":
            self._draw_battle()
        else:
            self._draw_map()
            if self.scene == "menu":
                self._draw_menu()
            elif self.scene == "saveload":
                self._draw_saveload()
            elif self.scene == "shop":
                self._draw_shop()
        nat.set_crt(self.crt_enabled)
        if self.flash_timer > 0:
            r, g, b, a = self.flash_rgba
            nat.fill_rect(0, 0, CW_W, CW_H, r, g, b, int(a * self.flash_timer / 15.0))
        if self.fade_alpha > 0:
            nat.fill_rect(0, 0, CW_W, CW_H, 0, 0, 0, self.fade_alpha)

    def _draw_char_sprite(self, char_name, char_idx, direction, pattern, px, py):
        if not char_name:
            return
        surf = self.assets.get_img("characters", char_name)
        if not surf:
            return
        is_big = char_name.startswith("$") or char_name.startswith("!$")
        if is_big:
            cw, ch = surf.width // 3, surf.height // 4
            bx, by = 0, 0
        else:
            cw, ch = surf.width // 12, surf.height // 8
            bx = (char_idx % 4) * 3 * cw
            by = (char_idx // 4) * 4 * ch
        pat = [0, 1, 2, 1][pattern & 3]
        row = DIR_ROW.get(direction, 0)
        sx = bx + pat * cw
        sy = by + row * ch
        dx = int(px + (TILE - cw) // 2)
        dy = int(py + TILE - ch)
        nat.blit(surf, dx, dy, sx, sy, cw, ch, 255, 0xFFFFFF)

    def _draw_map(self):
        mw, mh = self.map_data["width"], self.map_data["height"]
        cam_x = int(self.player.rx * TILE + TILE // 2 - CW_W // 2)
        cam_y = int(self.player.ry * TILE + TILE // 2 - CW_H // 2)
        cam_x = max(0, min(cam_x, max(0, mw * TILE - CW_W)))
        cam_y = max(0, min(cam_y, max(0, mh * TILE - CW_H)))
        af = (self.anim_tick // 24) & 3

        for layer in (0, 1, 2, 3):
            nat.draw_tilemap_layer(self.map_data["data"], mw, mh, cam_x, cam_y, layer, self.tileset_surfs, af, self.tileset_flags, 0)

        drawables = []
        for ev in self.events.values():
            if ev.page and not ev.transparent:
                drawables.append((ev.ry, ev.priority, "ev", ev))
        for vid, v in self.vehicles.items():
            if vid != self.current_vehicle and v["map_id"] == self.map_id and v["character_name"]:
                drawables.append((float(v["y"]), 1, "veh", v))
        if not self.player_transparent and self.party:
            drawables.append((self.player.ry, 1, "pl", self.player))
        drawables.sort(key=lambda t: (t[1], t[0]))

        for _, _, kind, obj in drawables:
            if kind == "pl":
                px = int(obj.rx * TILE) - cam_x
                py = int(obj.ry * TILE) - cam_y
                if self.current_vehicle >= 0:
                    v = self.vehicles[self.current_vehicle]
                    self._draw_char_sprite(v["character_name"], v["character_index"], obj.direction, obj.pattern, px, py)
                else:
                    ac = self.actors[self.party[0]]
                    self._draw_char_sprite(ac.character_name, ac.character_index, obj.direction, obj.pattern, px, py)
            elif kind == "veh":
                px = int(obj["x"] * TILE) - cam_x
                py = int(obj["y"] * TILE) - cam_y
                self._draw_char_sprite(obj["character_name"], obj["character_index"], 2, 1, px, py)
            else:
                px = int(obj.rx * TILE) - cam_x
                py = int(obj.ry * TILE) - cam_y
                if obj.character_name:
                    self._draw_char_sprite(obj.character_name, obj.character_index, obj.direction, obj.pattern, px, py)
                elif obj.tile_id > 0:
                    nat.draw_tile(obj.tile_id, px, py, self.tileset_surfs, af)

        for layer in (0, 1, 2, 3):
            nat.draw_tilemap_layer(self.map_data["data"], mw, mh, cam_x, cam_y, layer, self.tileset_surfs, af, self.tileset_flags, 1)

        # Draw active map animations (code 212)
        for a in self.map_anims:
            a.draw(cam_x, cam_y)

        for pid in sorted(self.pictures.keys()):
            pic = self.pictures[pid]
            surf = self.assets.get_img("pictures", pic["name"])
            if surf:
                dw = int(surf.width * pic["sx"] / 100.0)
                dh = int(surf.height * pic["sy"] / 100.0)
                dx = int(pic["x"] - (dw // 2 if pic["origin"] == 1 else 0))
                dy = int(pic["y"] - (dh // 2 if pic["origin"] == 1 else 0))
                nat.blit_scaled(surf, dx, dy, dw, dh, 0, 0, surf.width, surf.height, int(pic["opacity"]), 0xFFFFFF)

        if self.map_id in (39, 41) and not self.player_transparent and self.party:
            ac = self.actors[self.party[0]]
            px = int(self.player.rx * TILE) - cam_x
            py = int(self.player.ry * TILE) - cam_y
            self._draw_char_sprite(ac.character_name, ac.character_index, self.player.direction, self.player.pattern, px, py)

        if self.msg_active:
            my = 16 if self.msg_pos == 0 else (220 if self.msg_pos == 1 else CW_H - 180)
            nat.draw_window(self.assets.win_img, 16, my, CW_W - 32, 164, 230)
            tx = 36
            if self.msg_face[0]:
                fi = self.msg_face[1]
                nat.blit(self.msg_face[0], 32, my + 10, (fi % 4) * 144, (fi // 4) * 144, 144, 144, 255, 0xFFFFFF)
                tx = 190
            if self.msg_speaker:
                nat.draw_window(self.assets.win_img, 16, my - 44, 260, 42, 230)
                self.assets.draw_text(self.msg_speaker, 32, my - 32, 0xFFFFA0)
            for idx, line in enumerate(self.msg_lines[:4]):
                self.assets.draw_text(line, tx, my + 20 + idx * 32, 0xFFFFFF, max_w=CW_W - tx - 32)

        if self.choice_active:
            ch_h = len(self.choices) * 36 + 24
            ch_w = 300
            cx = CW_W - ch_w - 24
            cy = CW_H - ch_h - 190
            nat.draw_window(self.assets.win_img, cx, cy, ch_w, ch_h, 235)
            for i, c in enumerate(self.choices):
                col = 0xFFFF40 if i == self.choice_idx else 0xFFFFFF
                self.assets.draw_text(("> " if i == self.choice_idx else "  ") + c, cx + 16, cy + 14 + i * 36, col)

        if self.num_input_active:
            nw = len(self.num_digits) * 44 + 48
            nx = (CW_W - nw) // 2
            ny = CW_H - 280
            nat.draw_window(self.assets.win_img, nx, ny, nw, 84, 240)
            for i, d in enumerate(self.num_digits):
                col = 0xFFFF40 if i == self.num_cursor else 0xFFFFFF
                self.assets.draw_text(str(d), nx + 28 + i * 44, ny + 30, col, scale=1.5)

    def _draw_menu(self):
        nat.draw_window(self.assets.win_img, 16, 16, 220, 326, 235)
        opts = ["Items", "Skills", "Equip", "Status", "Options", "Save", "Load", "Quit"]
        for i, o in enumerate(opts):
            col = 0xFFFF40 if i == self.menu_idx else (0x808080 if (o == "Save" and not self.save_enabled) else 0xFFFFFF)
            self.assets.draw_text(("> " if i == self.menu_idx else "  ") + o, 32, 28 + i * 36, col)
        nat.draw_window(self.assets.win_img, 16, 352, 220, 64, 235)
        self.assets.draw_text(f"Gold: {self.gold}G", 32, 374, 0xFFFFA0)

        nat.draw_window(self.assets.win_img, 248, 16, CW_W - 264, CW_H - 32, 235)
        if self.menu_sub == "Options":
            self.assets.draw_text("OPTIONS (Left/Right or A)", 270, 34, 0xFFFFA0)
            spd_lbl = {20: "Fast", 40: "Normal", 60: "Slow"}.get(self.battle_log_speed, "Normal")
            rows = [
                ("Always Dash", "ON" if self.always_dash else "OFF"),
                ("BGM Volume", f"{self.bgm_volume}%"),
                ("SE Volume", f"{self.se_volume}%"),
                ("Battle Speed", spd_lbl),
                ("Cmd Remember", "ON" if self.command_remember else "OFF"),
                ("CRT Scanlines", "ON" if self.crt_enabled else "OFF"),
            ]
            for i, (k, v) in enumerate(rows):
                col = 0xFFFF40 if i == self.menu_sub_idx else 0xFFFFFF
                self.assets.draw_text(f"{'> ' if i == self.menu_sub_idx else '  '}{k}:", 270, 92 + i * 48, col)
                self.assets.draw_text(v, 580, 92 + i * 48, 0x99CCFF if i != self.menu_sub_idx else 0xFFFF40)
            return
        if self.menu_sub == "Items":
            self.assets.draw_text("ITEMS", 270, 32, 0xFFFFA0)
            items = [(iid, cnt) for iid, cnt in self.inventory["item"].items() if cnt > 0]
            if not items:
                self.assets.draw_text("(No items)", 270, 74, 0xA0A0A0)
            for i, (iid, cnt) in enumerate(items[:14]):
                col = 0xFFFF40 if i == self.menu_sub_idx else 0xFFFFFF
                self.assets.draw_text(f"{'> ' if i == self.menu_sub_idx else '  '}{self.db.items[iid]['name']} x{cnt}", 270, 72 + i * 32, col)
        elif self.menu_sub == "Skills" and self.party:
            ac = self.actors[self.party[self.menu_actor_idx % len(self.party)]]
            self.assets.draw_text(f"SKILLS - {ac.name} (MP {ac.mp}/{ac.mmp})", 270, 32, 0xFFFFA0)
            sks = [self.db.skills[sid] for sid in sorted(ac.skills) if sid < len(self.db.skills) and self.db.skills[sid]]
            for i, sk in enumerate(sks[:14]):
                col = 0xFFFF40 if i == self.menu_sub_idx else 0xFFFFFF
                self.assets.draw_text(f"{'> ' if i == self.menu_sub_idx else '  '}{sk['name']}  ({sk.get('mpCost', 0)} MP)", 270, 72 + i * 32, col)
        elif self.menu_sub == "Equip" and self.party:
            ac = self.actors[self.party[self.menu_actor_idx % len(self.party)]]
            self.assets.draw_text(f"EQUIP - {ac.name} (L/R: Actor)", 270, 32, 0xFFFFA0)
            self.assets.draw_text(f"ATK:{ac.atk} DEF:{ac.def_} MAT:{ac.mat} AGI:{ac.agi}", 270, 62, 0x99CCFF)
            slot_names = ["Weapon", "Shield", "Head", "Body", "Accessory"]
            for i, sn in enumerate(slot_names):
                eq_id = ac.equips[i]
                ename = "(None)"
                if eq_id > 0:
                    tbl = self.db.weapons if i == 0 else self.db.armors
                    if eq_id < len(tbl) and tbl[eq_id]:
                        ename = tbl[eq_id]["name"]
                col = 0xFFFF40 if (not self.equip_picking and i == self.equip_slot_idx) else 0xFFFFFF
                self.assets.draw_text(f"{'> ' if i == self.equip_slot_idx else '  '}{sn}: {ename}", 270, 102 + i * 36, col)
            if self.equip_picking:
                nat.draw_window(self.assets.win_img, 270, 290, 500, 280, 245)
                cands = self._get_owned_equips_for_slot(self.equip_slot_idx)
                for i, (_, label) in enumerate(cands[:7]):
                    col = 0xFFFF40 if i == self.equip_pick_idx else 0xFFFFFF
                    self.assets.draw_text(("> " if i == self.equip_pick_idx else "  ") + label, 290, 308 + i * 34, col)
        else:
            for i, aid in enumerate(self.party):
                ac = self.actors[aid]
                ry = 36 + i * 124
                self.assets.draw_text(f"{ac.name}   LV {ac.level}  (EXP {ac.exp}/{ac.next_level_exp()})", 270, ry, 0xFFFFFF)
                self.assets.draw_text(f"HP: {ac.hp}/{ac.mhp}   MP: {ac.mp}/{ac.mmp}", 270, ry + 30, 0x66CC40)
                self.assets.draw_text(f"ATK:{ac.atk} DEF:{ac.def_} MAT:{ac.mat} AGI:{ac.agi}", 270, ry + 60, 0x99CCFF)

    def _draw_saveload(self):
        nat.draw_window(self.assets.win_img, 80, 40, CW_W - 160, CW_H - 80, 240)
        title = "SAVE GAME" if self.save_mode == "save" else "LOAD GAME"
        self.assets.draw_text(title, 110, 62, 0xFFFFA0)
        for i in range(6):
            p = os.path.join(self.save_dir, f"slot{i+1}.json")
            label = f"Slot {i+1}: Saved" if os.path.isfile(p) else f"Slot {i+1}: (Empty)"
            col = 0xFFFF40 if i == self.save_idx else 0xFFFFFF
            self.assets.draw_text(("> " if i == self.save_idx else "  ") + label, 110, 116 + i * 64, col)

    def _draw_shop(self):
        nat.draw_window(self.assets.win_img, 40, 40, CW_W - 80, CW_H - 80, 240)
        self.assets.draw_text(f"SHOP [{self.shop_mode.upper()}] (L/R switch)  Gold: {self.gold}G", 64, 62, 0xFFFFA0)
        if self.shop_mode == "buy":
            avail = [(idx, g) for idx, g in enumerate(self.shop_goods) if not (self.one_time_mode and f"{self.shop_key}:{idx}" in self.one_time_bought)]
            for i, (_, g) in enumerate(avail[:12]):
                tbl = [self.db.items, self.db.weapons, self.db.armors][g[0]]
                obj = tbl[g[1]]
                price = g[3] if g[2] else obj["price"]
                col = 0xFFFF40 if i == self.shop_idx else 0xFFFFFF
                self.assets.draw_text(f"{'> ' if i == self.shop_idx else '  '}{obj['name']}  -  {price}G", 64, 110 + i * 36, col)
        else:
            sellable = []
            for kind, tbl in (("item", self.db.items), ("weapon", self.db.weapons), ("armor", self.db.armors)):
                for gid, cnt in self.inventory[kind].items():
                    if cnt > 0 and gid < len(tbl) and tbl[gid] and tbl[gid]["price"] > 0:
                        sellable.append((tbl[gid], cnt))
            for i, (obj, cnt) in enumerate(sellable[:12]):
                col = 0xFFFF40 if i == self.shop_idx else 0xFFFFFF
                self.assets.draw_text(f"{'> ' if i == self.shop_idx else '  '}{obj['name']} x{cnt}  ->  +{obj['price']//2}G", 64, 110 + i * 36, col)

    def _draw_battle(self):
        b = self.battle
        shake_x = random.randint(-6, 6) if self.battle_shake > 0 else 0
        shake_y = random.randint(-4, 4) if self.battle_shake > 0 else 0
        if b["bg"]:
            nat.blit_scaled(b["bg"], shake_x, shake_y, CW_W, CW_H, 0, 0, b["bg"].width, b["bg"].height, 255, 0xFFFFFF)

        # Draw enemies with hit blink/shake, attack telegraph flash, and defeat fade-out
        for idx, e in enumerate(b["enemies"]):
            if not e["alive"] and e["death_fade"] <= 0:
                continue
            surf = self.assets.get_img("enemies", e["battler"])
            if surf:
                vx = int(288 + (e["x"] / float(CW_W)) * 504)
                vy = int(340 + (e["y"] - 436) * 0.6)
                ex = max(284, min(CW_W - surf.width - 12, vx - surf.width // 2)) + shake_x
                ey = max(96, min(410 - surf.height, vy - surf.height)) + shake_y
                if e["hit_timer"] > 0:
                    ex += (-5 if (e["hit_timer"] & 2) else 5)
                    if (e["hit_timer"] & 2):
                        continue  # Classic NES hit blink
                op = int(255 * e["death_fade"] / 16.0) if (not e["alive"]) else 255
                tint = 0xFFFF80 if (e["atk_flash"] > 0 and (e["atk_flash"] & 2)) else 0xFFFFFF
                nat.blit(surf, ex, ey, 0, 0, surf.width, surf.height, op, tint)
                if b["phase"] == "target" and idx == b["target_idx"] and e["alive"]:
                    self.assets.draw_text("v " + e["name"], max(284, ex), max(92, ey - 24), 0xFFFF40)

        # Draw active RPG Maker battle sprite animations (Animations.json)
        for a in b["active_anims"]:
            a.draw(0, 0)

        # Top battle log (fits inside Chaos Warrior's baked top frame y=8..76)
        nat.fill_rect(14, 12, CW_W - 28, 66, 0, 0, 0, 220)
        for i, line in enumerate(b["log"][-2:]):
            self.assets.draw_text(line, 26, 18 + i * 28, 0xFFFFFF, max_w=CW_W - 52)

        # Left panel (fits inside baked left frame x=12..262, y=96..412)
        nat.fill_rect(14, 96, 246, 316, 0, 0, 0, 220)
        if b["phase"] in ("skill", "item"):
            title = "SKILLS" if b["phase"] == "skill" else "ITEMS"
            self.assets.draw_text(title, 26, 108, 0xFFFFA0)
            for i, entry in enumerate(b["sub_list"][:8]):
                label = f"{entry['name']} ({entry.get('mpCost',0)})" if b["phase"] == "skill" else f"{entry[0]['name']} x{entry[1]}"
                col = 0xFFFF40 if i == b["sub_idx"] else 0xFFFFFF
                self.assets.draw_text(("> " if i == b["sub_idx"] else "  ") + label, 22, 142 + i * 32, col, max_w=230)
        else:
            for i, c in enumerate(["Attack", "Skill", "Item", "Guard", "Escape"]):
                col = 0xFFFF40 if i == b["cmd_idx"] and b["phase"] == "cmd" else 0xFFFFFF
                self.assets.draw_text(("> " if i == b["cmd_idx"] else "  ") + c, 28, 120 + i * 44, col)

        # Bottom party status panel (fits inside baked bottom frame y=434..610)
        nat.fill_rect(14, 434, CW_W - 28, 174, 0, 0, 0, 220)
        for i, aid in enumerate(self.party):
            ac = self.actors[aid]
            self.assets.draw_text(f"{ac.name:10s} LV{ac.level:<2d}  HP:{ac.hp:3d}/{ac.mhp:<3d}  MP:{ac.mp:3d}/{ac.mmp:<3d}", 28, 448 + i * 38, 0xFFFFFF)

    def run(self):
        nat.init("Chaos Warrior")
        try:
            while nat.step():
                self.update()
                self.draw()
                nat.present()
        finally:
            nat.shutdown()
