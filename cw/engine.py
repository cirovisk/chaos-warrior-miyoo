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

# Button indices matching cw_native.c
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

# RPG Maker direction codes: 2=down, 4=left, 6=right, 8=up
DIR_DX = {2: 0, 4: -1, 6: 1, 8: 0}
DIR_DY = {2: 1, 4: 0, 6: 0, 8: -1}
DIR_ROW = {2: 0, 4: 1, 6: 2, 8: 3}

# RPG Maker text color palette (\C[n])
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
            # Case-insensitive fallback (Linux vs Windows filenames!)
            fdir = os.path.join(self.app_dir, "img", folder)
            if os.path.isdir(fdir):
                target = (name + ".png").lower()
                for fn in os.listdir(fdir):
                    if fn.lower() == target or fn.lower() == name.lower():
                        path = os.path.join(fdir, fn)
                        break
        surf = nat.load_png(path) if os.path.isfile(path) else None
        # Cap cache size for 128 MB Miyoo Mini RAM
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
                # Drop shadow for crisp readability
                nat.blit_scaled(self.font_img, cx + 2, cy + 2, dw, dh, g["sx"], g["sy"], sw, sh, 180, 0x000000)
                nat.blit_scaled(self.font_img, cx, cy, dw, dh, g["sx"], g["sy"], sw, sh, 255, cur_col)
                cx += dw + int(2 * scale)
            else:
                cx += int(10 * scale)
            i += 1
        return cx - int(x)

    def measure_text(self, text, scale=1.0):
        w = 0
        s = re.sub(r"\\[A-Za-z](\[\d+\])?", "", str(text))
        for ch in s:
            if ch == " ":
                w += int(10 * scale)
            else:
                g = self.font_map.get(ch) or self.font_map.get(ch.upper())
                w += (int(g["sw"] * scale) + int(2 * scale)) if g else int(10 * scale)
        return w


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

    def recover_all(self):
        self.hp = self.mhp
        self.mp = self.mmp
        self.states.clear()

    def to_dict(self):
        return {
            "id": self.id, "name": self.name, "class_id": self.class_id,
            "level": self.level, "exp": self.exp, "hp": self.hp, "mp": self.mp,
            "equips": self.equips, "skills": sorted(self.skills),
        }

    def from_dict(self, d):
        self.name = d.get("name", self.name)
        self.class_id = d.get("class_id", self.class_id)
        self.level = d.get("level", self.level)
        self.exp = d.get("exp", self.exp)
        self.equips = d.get("equips", self.equips)
        self.skills = set(d.get("skills", list(self.skills)))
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
        self.pattern = 1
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
        self.move_timer = 0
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
                self.pattern = img.get("pattern", 1)
                self.priority = found.get("priorityType", 1)
                self.through = found.get("through", False)
                self.move_speed = found.get("moveSpeed", 3)
                self.move_type = found.get("moveType", 0)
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
        self.choice_result = -1
        self.waiting_battle = False
        self.battle_result = 0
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
        if self.waiting_battle:
            if self.game.scene != "battle":
                self.waiting_battle = False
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
            code = cmd["code"]
            params = cmd["parameters"]
            indent = cmd["indent"]
            if self._exec(code, params, indent):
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

    def _exec(self, code, p, indent):
        g = self.game
        if code == 0:
            return False
        elif code == 101:  # Show Text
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
        elif code == 102:  # Show Choices
            choices = [g.format_text(c) for c in p[0]]
            cancel_type = p[1] if len(p) > 1 else -1
            default_type = p[2] if len(p) > 2 else 0
            g.open_choices(choices, cancel_type, default_type)
            self.waiting_choice = True
            return True
        elif code in (402, 403):
            self._skip_to_same_indent({404}, indent)
            return False
        elif code == 404:
            return False
        elif code == 111:  # Conditional Branch
            cond = g.eval_condition(p, self.event_id)
            if not cond:
                self._skip_to_same_indent({411, 412}, indent)
            return False
        elif code == 411:  # Else
            self._skip_to_same_indent({412}, indent)
            return False
        elif code == 412:  # End If
            return False
        elif code == 112:  # Loop
            return False
        elif code == 413:  # Repeat Above
            cmds, idx = self.stack[-1]
            j = idx - 2
            while j >= 0:
                if cmds[j]["indent"] == indent and cmds[j]["code"] == 112:
                    self.stack[-1] = (cmds, j + 1)
                    break
                j -= 1
            return True
        elif code == 113:  # Break Loop
            self._skip_to_same_indent({413}, indent - 1)
            return False
        elif code == 115:  # Exit Event Processing
            self.stack.clear()
            self.done = True
            return True
        elif code == 117:  # Common Event
            cid = p[0]
            if 0 < cid < len(g.db.common_events) and g.db.common_events[cid]:
                self.stack.append((g.db.common_events[cid]["list"], 0))
            return False
        elif code == 118:  # Label
            return False
        elif code == 119:  # Jump to Label
            target = p[0]
            cmds, _ = self.stack[-1]
            for j, c in enumerate(cmds):
                if c["code"] == 118 and c["parameters"][0] == target:
                    self.stack[-1] = (cmds, j + 1)
                    break
            return False
        elif code == 121:  # Control Switches
            val = (p[2] == 0)
            for sid in range(p[0], p[1] + 1):
                g.switches[sid] = val
            g.refresh_events()
            return False
        elif code == 122:  # Control Variables
            op, operand_type = p[2], p[3]
            val = g.eval_var_operand(operand_type, p[4:], self.event_id)
            for vid in range(p[0], p[1] + 1):
                cur = g.variables.get(vid, 0)
                if op == 0: cur = val
                elif op == 1: cur += val
                elif op == 2: cur -= val
                elif op == 3: cur *= val
                elif op == 4: cur = int(cur / val) if val else 0
                elif op == 5: cur = cur % val if val else 0
                g.variables[vid] = cur
            g.refresh_events()
            return False
        elif code == 123:  # Control Self Switch
            if self.event_id > 0:
                g.self_switches[(g.map_id, self.event_id, p[0])] = (p[1] == 0)
                g.refresh_events()
            return False
        elif code == 125:  # Change Gold
            amt = p[2] if p[1] == 0 else g.variables.get(p[2], 0)
            g.gold = max(0, g.gold + (amt if p[0] == 0 else -amt))
            return False
        elif code == 126:  # Change Items
            amt = p[3] if p[2] == 0 else g.variables.get(p[3], 0)
            g.gain_item("item", p[0], amt if p[1] == 0 else -amt)
            return False
        elif code == 127:  # Change Weapons
            amt = p[3] if p[2] == 0 else g.variables.get(p[3], 0)
            g.gain_item("weapon", p[0], amt if p[1] == 0 else -amt)
            return False
        elif code == 128:  # Change Armors
            amt = p[3] if p[2] == 0 else g.variables.get(p[3], 0)
            g.gain_item("armor", p[0], amt if p[1] == 0 else -amt)
            return False
        elif code == 129:  # Change Party Member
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
        elif code == 135:
            g.menu_enabled = (p[0] == 1)
            return False
        elif code == 136:
            g.encounter_enabled = (p[0] == 1)
            return False
        elif code == 137:
            g.save_enabled = (p[0] == 1)
            return False
        elif code == 201:  # Transfer Player
            if p[0] == 0:
                mid, tx, ty = p[1], p[2], p[3]
            else:
                mid = g.variables.get(p[1], g.map_id)
                tx = g.variables.get(p[2], 0)
                ty = g.variables.get(p[3], 0)
            d = p[4] if len(p) > 4 else 0
            g.transfer_player(mid, tx, ty, d)
            return True
        elif code == 203:  # Set Event Location
            ev = g.get_event(p[0], self.event_id)
            if ev:
                if p[1] == 0:
                    ev.x, ev.y = p[2], p[3]
                elif p[1] == 1:
                    ev.x = g.variables.get(p[2], ev.x)
                    ev.y = g.variables.get(p[3], ev.y)
                ev.rx, ev.ry = float(ev.x), float(ev.y)
            return False
        elif code == 205:  # Set Movement Route (execute immediately for vertical slice)
            char = g.get_character(p[0], self.event_id)
            route = p[1]
            if char and route:
                for mc in route.get("list", []):
                    c = mc["code"]
                    if c == 1: g.move_char(char, 2)
                    elif c == 2: g.move_char(char, 4)
                    elif c == 3: g.move_char(char, 6)
                    elif c == 4: g.move_char(char, 8)
                    elif c == 16: char.direction = 2
                    elif c == 17: char.direction = 4
                    elif c == 18: char.direction = 6
                    elif c == 19: char.direction = 8
                    elif c == 37: char.through = True
                    elif c == 38: char.through = False
                    elif c == 39: char.transparent = True
                    elif c == 40: char.transparent = False
                    elif c == 41:
                        char.character_name = mc["parameters"][0]
                        char.character_index = mc["parameters"][1]
                    elif c == 44:
                        g.play_se(mc["parameters"][0])
            return False
        elif code == 211:  # Change Transparency
            g.player_transparent = (p[0] == 0)
            return False
        elif code == 214:  # Erase Event
            if self.event_id in g.events:
                g.events[self.event_id].erased = True
                g.events[self.event_id].page = None
            return False
        elif code == 221:  # Fadeout
            g.fade_alpha = 255
            self.wait_frames = 12
            return True
        elif code == 222:  # Fadein
            g.fade_alpha = 0
            self.wait_frames = 8
            return True
        elif code == 230:  # Wait
            self.wait_frames = max(1, int(p[0] // 2))
            return True
        elif code == 231:  # Show Picture
            pid, name, origin, d_type, x, y, sx, sy, op = p[0], p[1], p[2], p[3], p[4], p[5], p[6], p[7], p[8]
            if d_type != 0:
                x = g.variables.get(x, 0)
                y = g.variables.get(y, 0)
            g.pictures[pid] = {"name": name, "origin": origin, "x": x, "y": y, "sx": sx, "sy": sy, "opacity": op}
            return False
        elif code == 232:  # Move Picture
            pid = p[0]
            if pid in g.pictures:
                pic = g.pictures[pid]
                x, y = (p[4], p[5]) if p[3] == 0 else (g.variables.get(p[4], 0), g.variables.get(p[5], 0))
                pic["x"], pic["y"], pic["sx"], pic["sy"], pic["opacity"] = x, y, p[6], p[7], p[8]
            return False
        elif code == 235:  # Erase Picture
            g.pictures.pop(p[0], None)
            return False
        elif code == 241:  # Play BGM
            g.play_bgm(p[0])
            return False
        elif code == 242:  # Fadeout BGM
            nat.stop_bgm()
            g.cur_bgm = ""
            return False
        elif code == 249:  # Play ME
            g.play_se(p[0], folder="me")
            return False
        elif code == 250:  # Play SE
            g.play_se(p[0])
            return False
        elif code == 301:  # Battle Processing
            tid = p[1] if p[0] == 0 else g.variables.get(p[1], 1)
            can_escape = p[2] if len(p) > 2 else True
            g.start_battle(tid, can_escape=can_escape)
            self.waiting_battle = True
            return True
        elif code == 302:  # Shop Processing
            goods = [p[:4]]
            cmds, idx = self.stack[-1]
            while idx < len(cmds) and cmds[idx]["code"] == 605:
                goods.append(cmds[idx]["parameters"][:4])
                idx += 1
            self.stack[-1] = (cmds, idx)
            g.open_shop(goods)
            return True
        elif code == 314:  # Recover All
            for aid in g.party:
                g.actors[aid].recover_all()
            return False
        elif code == 352:  # Open Save Screen
            g.open_save_menu(mode="save")
            return True
        elif code == 353:  # Game Over
            g.transfer_player(g.db.system["startMapId"], g.db.system["startX"], g.db.system["startY"], 2)
            return True
        elif code == 354:  # Return to Title
            g.transfer_player(g.db.system["startMapId"], g.db.system["startX"], g.db.system["startY"], 2)
            return True
        elif code == 355:  # Script
            g.exec_script(p[0])
            return False
        elif code == 357:  # Plugin Command
            return False
        return False


class SimpleChar:
    def __init__(self, x, y):
        self.x = x
        self.y = y
        self.rx = float(x)
        self.ry = float(y)
        self.direction = 2
        self.pattern = 1
        self.step_count = 0
        self.through = False
        self.transparent = False
        self.character_name = ""
        self.character_index = 0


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
        self.player_move_speed = 4.5
        self.menu_enabled = True
        self.save_enabled = True
        self.encounter_enabled = True
        self.steps = 0
        self.next_encounter = 20

        self.map_id = 0
        self.map_data = None
        self.tileset_surfs = [None] * 9
        self.tileset_flags = []
        self.events = {}
        self.pictures = {}
        self.fade_alpha = 0
        self.cur_bgm = ""
        self.anim_tick = 0

        self.main_interp = None
        self.scene = "map"  # "map", "menu", "shop", "battle", "saveload"

        # Message / Choice UI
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

        # Menu / Save / Shop / Battle state
        self.menu_idx = 0
        self.menu_sub = None
        self.menu_sub_idx = 0
        self.save_mode = "save"
        self.save_idx = 0
        self.shop_goods = []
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
        if ctype == 0:  # Switch
            return self.switches.get(p[1], False) == (p[2] == 0)
        elif ctype == 1:  # Variable
            a = self.variables.get(p[1], 0)
            b = p[3] if p[2] == 0 else self.variables.get(p[3], 0)
            op = p[4]
            if op == 0: return a == b
            if op == 1: return a >= b
            if op == 2: return a <= b
            if op == 3: return a > b
            if op == 4: return a < b
            if op == 5: return a != b
        elif ctype == 2:  # Self Switch
            return self.self_switches.get((self.map_id, event_id, p[1]), False) == (p[2] == 0)
        elif ctype == 4:  # Actor
            aid = p[1]
            sub = p[2]
            if sub == 0: return aid in self.party
            if aid in self.actors:
                ac = self.actors[aid]
                if sub == 3: return p[3] in ac.skills
                if sub == 4: return p[3] in ac.equips
                if sub == 5: return p[3] in ac.equips
                if sub == 6: return p[3] in ac.states
        elif ctype == 6:  # Character direction
            ch = self.get_character(p[1], event_id)
            return ch is not None and ch.direction == p[2]
        elif ctype == 7:  # Gold
            if p[2] == 0: return self.gold >= p[1]
            if p[2] == 1: return self.gold <= p[1]
            return self.gold < p[1]
        elif ctype == 8: return self.inventory["item"].get(p[1], 0) > 0
        elif ctype == 9: return self.inventory["weapon"].get(p[1], 0) > 0
        elif ctype == 10: return self.inventory["armor"].get(p[1], 0) > 0
        elif ctype == 11:  # Button
            bidx = BTN_NAME_TO_IDX.get(p[1], -1)
            if bidx < 0: return False
            mode = p[2] if len(p) > 2 else 0
            if mode == 1: return nat.btnp(bidx, 12, 4)
            return nat.btn(bidx)
        return False

    def eval_var_operand(self, otype, args, event_id):
        if otype == 0: return args[0]
        if otype == 1: return self.variables.get(args[0], 0)
        if otype == 2: return random.randint(args[0], args[1])
        if otype == 3:  # Game Data
            dtype, p1, p2 = args[0], args[1], args[2]
            if dtype == 0: return self.inventory["item"].get(p1, 0)
            if dtype == 1: return self.inventory["weapon"].get(p1, 0)
            if dtype == 2: return self.inventory["armor"].get(p1, 0)
            if dtype == 3 and p1 in self.actors:
                ac = self.actors[p1]
                return [ac.level, ac.exp, ac.hp, ac.mp, ac.mhp, ac.mmp, ac.atk, ac.def_, ac.mat, ac.mdf, ac.agi, ac.luk][min(p2, 11)]
            if dtype == 5:  # Character
                ch = self.get_character(p1, event_id)
                if ch:
                    if p2 == 0: return ch.x
                    if p2 == 1: return ch.y
                    if p2 == 2: return ch.direction
            if dtype == 7:  # Other
                if p1 == 0: return self.map_id
                if p1 == 1: return len(self.party)
                if p1 == 2: return self.gold
                if p1 == 3: return self.steps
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

    def get_event(self, eid, cur_eid):
        return self.events.get(cur_eid if eid == 0 else eid)

    def get_character(self, cid, cur_eid):
        if cid == -1:
            return self.player
        return self.get_event(cid, cur_eid)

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
            vol = (bgm.get("volume", 60) / 100.0) if isinstance(bgm, dict) else 0.6
            nat.play_bgm(p, vol, True)
            self.cur_bgm = name

    def play_se(self, se, folder="se"):
        name = se.get("name", "") if isinstance(se, dict) else str(se)
        if not name:
            return
        p = self.assets.get_audio_path(folder, name)
        if p:
            vol = (se.get("volume", 80) / 100.0) if isinstance(se, dict) else 0.8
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

    def open_shop(self, goods):
        self.shop_goods = goods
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
        self.pictures.clear()
        self.main_interp = None
        self.load_map(d["map_id"], d["x"], d["y"], d.get("dir", 2))
        return True

    def is_passable(self, x, y, d):
        mw, mh = self.map_data["width"], self.map_data["height"]
        if x < 0 or y < 0 or x >= mw or y >= mh:
            return False
        bit = (1 << (d // 2 - 1)) & 0x0F
        tiles = []
        # Tile events at (x, y) first (matches RPG Maker MZ allTiles)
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
            if (flag & 0x10) != 0:  # [*] No effect on passage
                continue
            if (flag & bit) == 0:  # [o] Passable
                return True
            if (flag & bit) == bit:  # [x] Impassable
                return False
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
        char.direction = d
        nx, ny = char.x + DIR_DX[d], char.y + DIR_DY[d]
        if char.through or self.can_move_to(char.x, char.y, d):
            char.x, char.y = nx, ny
            char.step_count += 1
            return True
        return False

    def start_battle(self, troop_id, can_escape=True):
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
                    "atk": ed["params"][2], "def": ed["params"][3], "mat": ed["params"][4],
                    "mdf": ed["params"][5], "agi": ed["params"][6],
                    "exp": ed["exp"], "gold": ed["gold"], "actions": ed.get("actions", []),
                    "alive": True,
                })
        bg_name = self.map_data.get("battleback1Name", "") or self.db.system.get("battleback1Name", "")
        self.battle = {
            "enemies": enemies, "can_escape": can_escape, "bg": self.assets.get_img("battlebacks1", bg_name),
            "phase": "cmd", "actor_idx": 0, "cmd_idx": 0, "target_idx": 0, "sub_idx": 0,
            "log": [f"{enemies[0]['name']} appeared!" if enemies else "Battle Start!"],
            "timer": 0,
        }
        if self.db.system.get("battleBgm", {}).get("name"):
            self.play_bgm(self.db.system["battleBgm"])
        self.scene = "battle"

    def update(self):
        self.anim_tick += 1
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

    def _update_map(self):
        # Message / Choice handling
        if self.choice_active:
            if nat.btnp(BTN_UP):
                self.choice_idx = (self.choice_idx - 1) % len(self.choices)
            elif nat.btnp(BTN_DOWN):
                self.choice_idx = (self.choice_idx + 1) % len(self.choices)
            elif nat.btnp(BTN_OK):
                self.last_choice = self.choice_idx
                self.choice_active = False
            elif nat.btnp(BTN_CANCEL) and self.choice_cancel >= 0:
                self.last_choice = self.choice_cancel
                self.choice_active = False
            return

        if self.msg_active:
            if nat.btnp(BTN_OK) or nat.btnp(BTN_CANCEL):
                self.msg_active = False
            return

        # Run parallel events
        for ev in list(self.events.values()):
            if ev.parallel_interp:
                ev.parallel_interp.update()
                if ev.parallel_interp.done and ev.page and ev.page["trigger"] == 4:
                    ev.parallel_interp = EventInterpreter(self, ev.page["list"], ev.id, parallel=True)

        # Check autorun events if no main interpreter running
        if not self.main_interp:
            for ev in self.events.values():
                if ev.page and ev.page["trigger"] == 3:
                    self.main_interp = EventInterpreter(self, ev.page["list"], ev.id)
                    break

        if self.main_interp:
            self.main_interp.update()
            if self.main_interp.done:
                self.main_interp = None
            return

        # Smooth player movement interpolation
        spd = 0.14 if nat.btn(BTN_SHIFT) else 0.10
        moving = abs(self.player.rx - self.player.x) > 0.01 or abs(self.player.ry - self.player.y) > 0.01
        if moving:
            dx = self.player.x - self.player.rx
            dy = self.player.y - self.player.ry
            self.player.rx = self.player.x if abs(dx) <= spd else self.player.rx + math.copysign(spd, dx)
            self.player.ry = self.player.y if abs(dy) <= spd else self.player.ry + math.copysign(spd, dy)
            self.player.pattern = (self.anim_tick // 8) % 4
            if abs(self.player.rx - self.player.x) <= 0.01 and abs(self.player.ry - self.player.y) <= 0.01:
                self._on_player_step_complete()
            return

        # Open menu
        if self.menu_enabled and (nat.btnp(BTN_MENU) or nat.btnp(BTN_CANCEL)):
            self.scene = "menu"
            self.menu_idx = 0
            self.menu_sub = None
            return

        # Action button -> trigger facing/here event
        if nat.btnp(BTN_OK):
            if self._try_trigger_action():
                return

        # D-Pad movement
        move_dir = 0
        if nat.btn(BTN_UP): move_dir = 8
        elif nat.btn(BTN_DOWN): move_dir = 2
        elif nat.btn(BTN_LEFT): move_dir = 4
        elif nat.btn(BTN_RIGHT): move_dir = 6

        if move_dir:
            self.player.direction = move_dir
            nx, ny = self.player.x + DIR_DX[move_dir], self.player.y + DIR_DY[move_dir]
            # Check player touch event on target tile
            for ev in self.events.values():
                if ev.page and ev.x == nx and ev.y == ny and ev.page["trigger"] in (1, 2) and ev.priority == 1:
                    self.main_interp = EventInterpreter(self, ev.page["list"], ev.id)
                    return
            if self.can_move_to(self.player.x, self.player.y, move_dir):
                self.player.x, self.player.y = nx, ny
                self.steps += 1

    def _on_player_step_complete(self):
        # Check underfoot player-touch event
        for ev in self.events.values():
            if ev.page and ev.x == self.player.x and ev.y == self.player.y and ev.page["trigger"] in (1, 2):
                self.main_interp = EventInterpreter(self, ev.page["list"], ev.id)
                return
        # Random encounter check
        enc_list = self.map_data.get("encounterList", [])
        if self.encounter_enabled and enc_list:
            self.next_encounter -= 1
            if self.next_encounter <= 0:
                self.next_encounter = random.randint(12, max(15, self.map_data.get("encounterStep", 30)))
                e = random.choice(enc_list)
                self.start_battle(e["troopId"], can_escape=True)

    def _try_trigger_action(self):
        # Underfoot first, then facing tile
        fx = self.player.x + DIR_DX[self.player.direction]
        fy = self.player.y + DIR_DY[self.player.direction]
        for (tx, ty) in ((self.player.x, self.player.y), (fx, fy)):
            for ev in self.events.values():
                if ev.page and ev.x == tx and ev.y == ty and ev.page["trigger"] == 0:
                    self.main_interp = EventInterpreter(self, ev.page["list"], ev.id)
                    return True
        return False

    def _update_menu(self):
        opts = ["Items", "Equip", "Status", "Save", "Load", "Quit"]
        if self.menu_sub is None:
            if nat.btnp(BTN_UP): self.menu_idx = (self.menu_idx - 1) % len(opts)
            elif nat.btnp(BTN_DOWN): self.menu_idx = (self.menu_idx + 1) % len(opts)
            elif nat.btnp(BTN_CANCEL) or nat.btnp(BTN_MENU): self.scene = "map"
            elif nat.btnp(BTN_OK):
                sel = opts[self.menu_idx]
                if sel == "Save": self.open_save_menu("save")
                elif sel == "Load": self.open_save_menu("load")
                elif sel == "Quit": nat.quit()
                else:
                    self.menu_sub = sel
                    self.menu_sub_idx = 0
        else:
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
                            if it.get("consumable", True):
                                self.gain_item("item", iid, -1)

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
        if not self.shop_goods:
            return
        if nat.btnp(BTN_UP): self.shop_idx = (self.shop_idx - 1) % len(self.shop_goods)
        elif nat.btnp(BTN_DOWN): self.shop_idx = (self.shop_idx + 1) % len(self.shop_goods)
        elif nat.btnp(BTN_OK):
            gtype, gid, custom_price, price_val = self.shop_goods[self.shop_idx]
            tbl = [self.db.items, self.db.weapons, self.db.armors][gtype]
            kind = ["item", "weapon", "armor"][gtype]
            obj = tbl[gid]
            price = price_val if custom_price else obj["price"]
            if self.gold >= price:
                self.gold -= price
                self.gain_item(kind, gid, 1)

    def _update_battle(self):
        b = self.battle
        if b["phase"] == "end":
            if nat.btnp(BTN_OK) or nat.btnp(BTN_CANCEL):
                self.scene = "map"
                if self.map_data.get("autoplayBgm") and self.map_data.get("bgm", {}).get("name"):
                    self.play_bgm(self.map_data["bgm"])
            return

        if b["phase"] == "cmd":
            cmds = ["Attack", "Skill", "Guard", "Escape"]
            if nat.btnp(BTN_UP): b["cmd_idx"] = (b["cmd_idx"] - 1) % len(cmds)
            elif nat.btnp(BTN_DOWN): b["cmd_idx"] = (b["cmd_idx"] + 1) % len(cmds)
            elif nat.btnp(BTN_OK):
                sel = cmds[b["cmd_idx"]]
                if sel == "Escape" and b["can_escape"]:
                    b["log"].append("Escaped safely!")
                    b["phase"] = "end"
                    return
                self._execute_battle_turn(sel)

    def _execute_battle_turn(self, action):
        b = self.battle
        alive_enemies = [e for e in b["enemies"] if e["alive"]]
        if not alive_enemies:
            b["phase"] = "end"
            return
        b["log"] = []
        # Player party acts
        for aid in self.party:
            ac = self.actors[aid]
            if ac.hp <= 0:
                continue
            target = next((e for e in b["enemies"] if e["alive"]), None)
            if not target:
                break
            if action == "Guard":
                b["log"].append(f"{ac.name} defends!")
            elif action == "Skill" and ac.mp >= 5:
                ac.mp -= 5
                dmg = max(1, int((ac.mat * 4 - target["mdf"] * 2) * random.uniform(0.9, 1.1)))
                target["hp"] = max(0, target["hp"] - dmg)
                b["log"].append(f"{ac.name} casts magic! {dmg} dmg to {target['name']}!")
            else:
                dmg = max(1, int((ac.atk * 4 - target["def"] * 2) * random.uniform(0.9, 1.1)))
                target["hp"] = max(0, target["hp"] - dmg)
                b["log"].append(f"{ac.name} attacks {target['name']} for {dmg}!")
            if target["hp"] <= 0:
                target["alive"] = False
                b["log"].append(f"{target['name']} defeated!")

        # Victory check
        if not any(e["alive"] for e in b["enemies"]):
            exp = sum(e["exp"] for e in b["enemies"])
            gold = sum(e["gold"] for e in b["enemies"])
            self.gold += gold
            b["log"].append(f"Victory! +{exp} EXP, +{gold}G")
            for aid in self.party:
                if self.actors[aid].gain_exp(exp):
                    b["log"].append(f"{self.actors[aid].name} leveled up to LV {self.actors[aid].level}!")
            b["phase"] = "end"
            return

        # Enemies act
        for e in b["enemies"]:
            if not e["alive"]:
                continue
            living = [self.actors[aid] for aid in self.party if self.actors[aid].hp > 0]
            if not living:
                break
            ac = random.choice(living)
            dmg = max(1, int((e["atk"] * 4 - ac.def_ * 2) * random.uniform(0.85, 1.15)))
            if action == "Guard":
                dmg = max(1, dmg // 2)
            ac.hp = max(0, ac.hp - dmg)
            b["log"].append(f"{e['name']} hits {ac.name} for {dmg}!")

        if not any(self.actors[aid].hp > 0 for aid in self.party):
            b["log"].append("Party defeated...")
            for aid in self.party:
                self.actors[aid].recover_all()
            b["phase"] = "end"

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

        # Lower tile pass (all 4 layers where star flag 0x10 is NOT set)
        for layer in (0, 1, 2, 3):
            nat.draw_tilemap_layer(self.map_data["data"], mw, mh, cam_x, cam_y, layer, self.tileset_surfs, af, self.tileset_flags, 0)

        # Draw events + player sorted by Y
        drawables = []
        for ev in self.events.values():
            if ev.page and not ev.transparent:
                drawables.append((ev.ry, ev.priority, "ev", ev))
        if not self.player_transparent and self.party:
            drawables.append((self.player.ry, 1, "pl", self.player))
        drawables.sort(key=lambda t: (t[1], t[0]))

        for _, _, kind, obj in drawables:
            px = int(obj.rx * TILE) - cam_x
            py = int(obj.ry * TILE) - cam_y
            if kind == "pl":
                ac = self.actors[self.party[0]]
                self._draw_char_sprite(ac.character_name, ac.character_index, obj.direction, obj.pattern, px, py)
            else:
                if obj.character_name:
                    self._draw_char_sprite(obj.character_name, obj.character_index, obj.direction, obj.pattern, px, py)

        # Upper tile pass (only star tiles where flag & 0x10 != 0)
        for layer in (0, 1, 2, 3):
            nat.draw_tilemap_layer(self.map_data["data"], mw, mh, cam_x, cam_y, layer, self.tileset_surfs, af, self.tileset_flags, 1)

        # Pictures
        for pid in sorted(self.pictures.keys()):
            pic = self.pictures[pid]
            surf = self.assets.get_img("pictures", pic["name"])
            if surf:
                dw = int(surf.width * pic["sx"] / 100.0)
                dh = int(surf.height * pic["sy"] / 100.0)
                dx = int(pic["x"] - (dw // 2 if pic["origin"] == 1 else 0))
                dy = int(pic["y"] - (dh // 2 if pic["origin"] == 1 else 0))
                nat.blit_scaled(surf, dx, dy, dw, dh, 0, 0, surf.width, surf.height, int(pic["opacity"]), 0xFFFFFF)

        # On custom Title Screen map (Map039), draw Menu Pointer actor above title picture
        if self.map_id == 39 and not self.player_transparent and self.party:
            ac = self.actors[self.party[0]]
            px = int(self.player.rx * TILE) - cam_x
            py = int(self.player.ry * TILE) - cam_y
            self._draw_char_sprite(ac.character_name, ac.character_index, self.player.direction, self.player.pattern, px, py)

        # Message box
        if self.msg_active:
            my = 16 if self.msg_pos == 0 else (220 if self.msg_pos == 1 else CW_H - 180)
            nat.draw_window(self.assets.win_img, 16, my, CW_W - 32, 164, 230)
            tx = 36
            if self.msg_face[0]:
                fi = self.msg_face[1]
                nat.blit(self.msg_face[0], 32, my + 10, (fi % 4) * 144, (fi // 4) * 144, 144, 144, 255, 0xFFFFFF)
                tx = 190
            if self.msg_speaker:
                nat.draw_window(self.assets.win_img, 16, my - 44, 240, 42, 230)
                self.assets.draw_text(self.msg_speaker, 32, my - 32, 0xFFFFA0)
            for idx, line in enumerate(self.msg_lines[:4]):
                self.assets.draw_text(line, tx, my + 20 + idx * 32, 0xFFFFFF, max_w=CW_W - tx - 32)

        # Choice box
        if self.choice_active:
            ch_h = len(self.choices) * 36 + 24
            ch_w = 280
            cx = CW_W - ch_w - 24
            cy = CW_H - ch_h - 190
            nat.draw_window(self.assets.win_img, cx, cy, ch_w, ch_h, 235)
            for i, c in enumerate(self.choices):
                col = 0xFFFF40 if i == self.choice_idx else 0xFFFFFF
                prefix = "> " if i == self.choice_idx else "  "
                self.assets.draw_text(prefix + c, cx + 16, cy + 14 + i * 36, col)

    def _draw_menu(self):
        nat.draw_window(self.assets.win_img, 16, 16, 220, 260, 235)
        opts = ["Items", "Equip", "Status", "Save", "Load", "Quit"]
        for i, o in enumerate(opts):
            col = 0xFFFF40 if i == self.menu_idx else 0xFFFFFF
            self.assets.draw_text(("> " if i == self.menu_idx else "  ") + o, 32, 34 + i * 36, col)
        nat.draw_window(self.assets.win_img, 16, 286, 220, 64, 235)
        self.assets.draw_text(f"Gold: {self.gold}G", 32, 308, 0xFFFFA0)

        nat.draw_window(self.assets.win_img, 248, 16, CW_W - 264, CW_H - 32, 235)
        if self.menu_sub == "Items":
            self.assets.draw_text("ITEMS", 270, 32, 0xFFFFA0)
            items = [(iid, cnt) for iid, cnt in self.inventory["item"].items() if cnt > 0]
            if not items:
                self.assets.draw_text("(No items)", 270, 74, 0xA0A0A0)
            for i, (iid, cnt) in enumerate(items[:14]):
                col = 0xFFFF40 if i == self.menu_sub_idx else 0xFFFFFF
                self.assets.draw_text(f"{self.db.items[iid]['name']} x{cnt}", 270, 72 + i * 32, col)
        else:
            for i, aid in enumerate(self.party):
                ac = self.actors[aid]
                ry = 36 + i * 120
                self.assets.draw_text(f"{ac.name}   LV {ac.level}", 270, ry, 0xFFFFFF)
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
        self.assets.draw_text(f"SHOP   Gold: {self.gold}G", 64, 62, 0xFFFFA0)
        for i, g in enumerate(self.shop_goods[:12]):
            tbl = [self.db.items, self.db.weapons, self.db.armors][g[0]]
            obj = tbl[g[1]]
            price = g[3] if g[2] else obj["price"]
            col = 0xFFFF40 if i == self.shop_idx else 0xFFFFFF
            self.assets.draw_text(f"{'> ' if i == self.shop_idx else '  '}{obj['name']}  -  {price}G", 64, 110 + i * 36, col)

    def _draw_battle(self):
        b = self.battle
        if b["bg"]:
            nat.blit_scaled(b["bg"], 0, 0, CW_W, CW_H - 180, 0, 0, b["bg"].width, b["bg"].height, 255, 0xFFFFFF)
        # Enemies
        for e in b["enemies"]:
            if not e["alive"]:
                continue
            surf = self.assets.get_img("enemies", e["battler"])
            if surf:
                nat.blit(surf, int(e["x"] - surf.width // 2), int(e["y"] - surf.height // 2), 0, 0, surf.width, surf.height, 255, 0xFFFFFF)
        # Battle log
        nat.draw_window(self.assets.win_img, 16, 16, CW_W - 32, 110, 220)
        for i, line in enumerate(b["log"][-3:]):
            self.assets.draw_text(line, 32, 28 + i * 28, 0xFFFFFF)
        # Command + Party status
        nat.draw_window(self.assets.win_img, 16, CW_H - 180, 200, 164, 235)
        for i, c in enumerate(["Attack", "Skill", "Guard", "Escape"]):
            col = 0xFFFF40 if i == b["cmd_idx"] and b["phase"] == "cmd" else 0xFFFFFF
            self.assets.draw_text(("> " if i == b["cmd_idx"] else "  ") + c, 32, CW_H - 164 + i * 34, col)
        nat.draw_window(self.assets.win_img, 224, CW_H - 180, CW_W - 240, 164, 235)
        for i, aid in enumerate(self.party):
            ac = self.actors[aid]
            self.assets.draw_text(f"{ac.name} LV{ac.level}  HP:{ac.hp}/{ac.mhp}  MP:{ac.mp}/{ac.mmp}", 244, CW_H - 160 + i * 34, 0xFFFFFF)

    def run(self):
        nat.init("Chaos Warrior")
        try:
            while nat.step():
                self.update()
                self.draw()
                nat.present()
        finally:
            nat.shutdown()
