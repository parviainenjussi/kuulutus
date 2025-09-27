#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import os
import csv
import json
import asyncio
import tempfile
import threading
from datetime import datetime
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import winsound
import ctypes

import edge_tts

APP_TITLE = "Junnukiekko Kuulutus (Edge-TTS, ohjeiden mukaiset fraasit + esikatselu)"

FI_VOICES = ["fi-FI-SelmaNeural", "fi-FI-ArttuNeural"]

ORDINALS_FI = {
    1: "ensimmäinen", 2: "toinen", 3: "kolmas", 4: "neljäs",
    5: "viides", 6: "kuudes", 7: "seitsemäs", 8: "kahdeksas",
    9: "yhdeksäs", 10: "kymmenes", 11: "yhdestoista", 12: "kahdestoista"
}

def ordinal_fi(n):
    if not n:
        return ""
    try:
        n = int(n)
    except Exception:
        return f"{n}."
    return ORDINALS_FI.get(n, f"{n}.")

def mmss(val, default="00:00"):
    t = (val or "").strip()
    return t if t else default

# ---------- Joukkue ----------
class Team:
    def __init__(self, name=""):
        self.name = name
        self.roster = {}  # "num" -> {"name": str, "pos": str}

    def load_csv(self, path: str) -> int:
        self.roster.clear()
        count = 0
        with open(path, "r", encoding="utf-8-sig") as f:
            for row in csv.reader(f, delimiter=";"):
                if not row or len(row) < 2:
                    continue
                num = (row[0] or "").strip()
                name = (row[1] or "").strip()
                pos = (row[2] or "H").strip() if len(row) > 2 else "H"
                if not num:
                    continue
                self.roster[num] = {"name": name, "pos": pos}
                count += 1
        return count

    def name_by_number(self, num: str) -> str:
        if not num:
            return ""
        rec = self.roster.get(str(num))
        return rec["name"] if rec else f"#{num}"

# ---------- Edge-TTS kuuluttaja (WAV + winsound) ----------

class Announcer:
    def __init__(self):
        self.voice = "fi-FI-SelmaNeural"
        self.rate = "+0%"
        self.volume = "+0%"

    def set_voice(self, voice: str):
        if voice:
            self.voice = voice

    def set_rate_percent(self, pct: int):
        pct = max(-50, min(50, int(pct)))
        self.rate = f"{'+' if pct >= 0 else ''}{pct}%"

    def set_volume_percent(self, pct: int):
        pct = max(-50, min(50, int(pct)))
        self.volume = f"{'+' if pct >= 0 else ''}{pct}%"

    async def _synthesize(self, text: str, out_path: str, voice_override: str | None = None):
        # Huom: EI format= … -> tallentaa oletuksena MP3:n
        communicate = edge_tts.Communicate(
            text,
            voice=voice_override or self.voice,
            rate=self.rate,
            volume=self.volume
        )
        await communicate.save(out_path)

    # --- MCI-soitto MP3:lle (hiljainen, ei avaa WMP:tä) ---
    def _mci_play_blocking(self, path: str):
        mci = ctypes.windll.winmm.mciSendStringW
        alias = f"mp3_{os.getpid()}"
        mci(f'open "{path}" type mpegvideo alias {alias}', None, 0, None)
        try:
            mci(f'play {alias} wait', None, 0, None)  # wait = blokkava, mutta ajetaan säikeessä
        finally:
            mci(f'stop {alias}', None, 0, None)
            mci(f'close {alias}', None, 0, None)

    def say(self, text: str):
        text = (text or "").strip()
        if not text:
            return
        threading.Thread(target=self._worker, args=(text,), daemon=True).start()

    def _worker(self, text: str):
        tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".mp3")
        tmp_path = tmp.name
        tmp.close()
        try:
            try:
                asyncio.run(self._synthesize(text, tmp_path))
            except Exception:
                # Fallback Selmaan, jos valittu ääni ei toimi
                if self.voice != "fi-FI-SelmaNeural":
                    asyncio.run(self._synthesize(text, tmp_path, voice_override="fi-FI-SelmaNeural"))
                else:
                    raise
            self._mci_play_blocking(tmp_path)
        except Exception as e:
            print("TTS-virhe:", e)
        finally:
            try:
                os.remove(tmp_path)
            except Exception:
                pass


# ---------- Apufunktio kuulutuksiin ----------
def join_players(team: Team, nums: list[str]) -> str:
    parts = []
    for n in nums:
        n = str(n)
        parts.append(f"numero {n} {team.name_by_number(n)}")
    return ", ".join(parts)

# ---------- Sovellus ----------
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(APP_TITLE)
        self.geometry("1260x900")

        self.ann = Announcer()
        self.home = Team("Koti")
        self.away = Team("Vieras")
        self.event_log = []  # list of (ts, type, payload)

        self._build_ui()
        self._bind_hotkeys()
		
# 🔧 LISÄÄ NÄMÄ KAKSI APUMETODIA
    def _team_obj(self, key: str):
        """Palauta Team-olio tekstin 'Koti' / 'Vieras' perusteella."""
        return self.home if (key or "").strip() == "Koti" else self.away

    def _team_name(self, key: str) -> str:
        """Palauta joukkueen nimi UI-kentistä ('Koti' / 'Vieras')."""
        return (self.home_name_var.get().strip() if (key or "").strip() == "Koti"
                else self.away_name_var.get().strip())
    # ----- UI -----
    def _build_ui(self):
        root = ttk.Frame(self)
        root.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)

        # Ylärivi: joukkueiden nimet, CSV-lataus, testiääni
        top = ttk.Frame(root)
        top.pack(fill=tk.X)

        self.home_name_var = tk.StringVar(value="Koti")
        self.away_name_var = tk.StringVar(value="Vieras")

        ttk.Label(top, text="Koti").grid(row=0, column=0, sticky="w")
        ttk.Entry(top, textvariable=self.home_name_var, width=22).grid(row=0, column=1, padx=4)
        ttk.Button(top, text="Lataa koti CSV", command=self.load_home_csv).grid(row=0, column=2, padx=4)

        ttk.Label(top, text="Vieras").grid(row=0, column=3, sticky="w", padx=(16, 4))
        ttk.Entry(top, textvariable=self.away_name_var, width=22).grid(row=0, column=4, padx=4)
        ttk.Button(top, text="Lataa vieras CSV", command=self.load_away_csv).grid(row=0, column=5, padx=4)

        ttk.Button(top, text="Testiääni (F1)", command=self.test_voice).grid(row=0, column=6, padx=(16, 4))

        # Ääniosio
        voicef = ttk.LabelFrame(root, text="Ääni (Edge-TTS)")
        voicef.pack(fill=tk.X, pady=6)

        ttk.Label(voicef, text="Ääni").grid(row=0, column=0, sticky="w")
        self.voice_combo = ttk.Combobox(voicef, state="readonly", values=FI_VOICES, width=30)
        self.voice_combo.set(FI_VOICES[0])
        self.voice_combo.grid(row=0, column=1, sticky="we", padx=6)
        ttk.Button(voicef, text="Aseta", command=lambda: self.ann.set_voice(self.voice_combo.get())).grid(row=0, column=2, padx=6)

        ttk.Label(voicef, text="Nopeus (−50…+50 %)").grid(row=1, column=0, sticky="w", pady=(6, 0))
        self.rate_scale = tk.Scale(voicef, from_=-50, to=50, orient=tk.HORIZONTAL,
                                   command=lambda v: self.ann.set_rate_percent(int(float(v))))
        self.rate_scale.set(0)
        self.rate_scale.grid(row=1, column=1, sticky="we", padx=6)

        ttk.Label(voicef, text="Voimakkuus (−50…+50 %)").grid(row=2, column=0, sticky="w", pady=(6, 0))
        self.vol_scale = tk.Scale(voicef, from_=-50, to=50, orient=tk.HORIZONTAL,
                                  command=lambda v: self.ann.set_volume_percent(int(float(v))))
        self.vol_scale.set(0)
        self.vol_scale.grid(row=2, column=1, sticky="we", padx=6)

        voicef.columnconfigure(1, weight=1)

        # Ennen ottelua -napit
        pre_tabs = ttk.Notebook(root)
        pre_tabs.pack(fill=tk.X, pady=(6, 0))

        pre = ttk.Frame(pre_tabs)
        pre_tabs.add(pre, text="Ennen ottelua")
        ttk.Button(pre, text="Kunnioita peliä", command=self.announce_respect_game).grid(row=0, column=0, padx=6, pady=6, sticky="w")
        ttk.Button(pre, text="Kokoonpanot (vieras → koti)", command=self.announce_lineups).grid(row=0, column=1, padx=6, pady=6, sticky="w")
        ttk.Button(pre, text="Turvakuulutus", command=self.announce_safety).grid(row=0, column=2, padx=6, pady=6, sticky="w")

        # Keskiosa: rosterit vasemmalla, välilehdet oikealla
        mid = ttk.Frame(root)
        mid.pack(fill=tk.BOTH, expand=True)

        # Rosterit
        left = ttk.LabelFrame(mid, text="Kokoonpanot")
        left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 6))
        self.search_var = tk.StringVar()
        ttk.Entry(left, textvariable=self.search_var).pack(fill=tk.X, padx=6, pady=(6, 0))
        self.search_var.trace_add('write', lambda *_: self._refresh_rosters())
        ttk.Label(left, text="Koti").pack(anchor="w", padx=6, pady=(6, 0))
        self.home_list = tk.Listbox(left, exportselection=False)
        self.home_list.pack(fill=tk.BOTH, expand=True, padx=6)
        ttk.Label(left, text="Vieras").pack(anchor="w", padx=6, pady=(6, 0))
        self.away_list = tk.Listbox(left, exportselection=False)
        self.away_list.pack(fill=tk.BOTH, expand=True, padx=6, pady=(0, 6))

        # Välilehdet oikealle
        tabs = ttk.Notebook(mid)
        tabs.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        # --- Maali ---
        g = ttk.Frame(tabs)
        tabs.add(g, text="Maali (F2)")

        self.goal_team = tk.StringVar(value="Koti")
        self.goal_order = tk.StringVar()
        self.goal_time = tk.StringVar(value="00:00")
        self.goal_type = tk.StringVar(value="Tasaviisikot")  # Tasaviisikot | Ylivoima | Alivoima | Tyhjiin
        self.goal_scorer = tk.StringVar()
        self.goal_a1 = tk.StringVar()
        self.goal_a2 = tk.StringVar()
        self.goal_preview = tk.StringVar(value="")

        r = 0
        ttk.Label(g, text="Joukkue").grid(row=r, column=0, sticky="e")
        ttk.Combobox(g, values=["Koti", "Vieras"], textvariable=self.goal_team, state="readonly", width=10)\
            .grid(row=r, column=1, sticky="w", padx=4, pady=4); r += 1

        ttk.Label(g, text="Monesko maali").grid(row=r, column=0, sticky="e")
        ttk.Entry(g, textvariable=self.goal_order, width=10).grid(row=r, column=1, sticky="w", padx=4); r += 1

        ttk.Label(g, text="Peliaika mm:ss").grid(row=r, column=0, sticky="e")
        ttk.Entry(g, textvariable=self.goal_time, width=10).grid(row=r, column=1, sticky="w", padx=4); r += 1

        ttk.Label(g, text="Tyyppi").grid(row=r, column=0, sticky="e")
        ttk.Combobox(g, values=["Tasaviisikot", "Ylivoima", "Alivoima", "Tyhjiin"],
                     textvariable=self.goal_type, state="readonly")\
            .grid(row=r, column=1, sticky="w", padx=4); r += 1

        ttk.Label(g, text="Maalintekijä nro").grid(row=r, column=0, sticky="e")
        ttk.Entry(g, textvariable=self.goal_scorer, width=10).grid(row=r, column=1, sticky="w", padx=4); r += 1

        ttk.Label(g, text="Syöttäjä 1 nro").grid(row=r, column=0, sticky="e")
        ttk.Entry(g, textvariable=self.goal_a1, width=10).grid(row=r, column=1, sticky="w", padx=4); r += 1

        ttk.Label(g, text="Syöttäjä 2 nro").grid(row=r, column=0, sticky="e")
        ttk.Entry(g, textvariable=self.goal_a2, width=10).grid(row=r, column=1, sticky="w", padx=4); r += 1

        ttk.Label(g, textvariable=self.goal_preview, wraplength=560, foreground="#444")\
            .grid(row=r, column=0, columnspan=2, sticky="we", padx=2, pady=(6, 2)); r += 1

        ttk.Button(g, text="Kuuluta maali (F2)", command=self.announce_goal)\
            .grid(row=r, column=0, columnspan=2, sticky="we", pady=8)

        for v in [self.goal_team, self.goal_order, self.goal_time, self.goal_type,
                  self.goal_scorer, self.goal_a1, self.goal_a2]:
            v.trace_add('write', lambda *_: self._build_goal_preview())
        self._build_goal_preview()

        # --- Rangaistus ---
        p = ttk.Frame(tabs)
        tabs.add(p, text="Rangaistus (F3)")

        self.pen_team = tk.StringVar(value="Koti")
        self.pen_time = tk.StringVar(value="00:00")
        self.pen_type = tk.StringVar(value="Pieni 2min")
        self.pen_player = tk.StringVar()
        self.pen_reason = tk.StringVar(value="Koukkaaminen")
        self.pen_served_by = tk.StringVar()
        self.pen_preview = tk.StringVar(value="")

        r = 0
        ttk.Label(p, text="Joukkue").grid(row=r, column=0, sticky="e")
        ttk.Combobox(p, values=["Koti", "Vieras"], textvariable=self.pen_team, state="readonly", width=10)\
            .grid(row=r, column=1, sticky="w", padx=4, pady=4); r += 1

        ttk.Label(p, text="Peliaika mm:ss").grid(row=r, column=0, sticky="e")
        ttk.Entry(p, textvariable=self.pen_time, width=10).grid(row=r, column=1, sticky="w", padx=4); r += 1

        ttk.Label(p, text="Tyyppi").grid(row=r, column=0, sticky="e")
        ttk.Combobox(p, values=["Pieni 2min", "Pieni + Käytös 2+10", "Iso + PR 5+PR", "Ottelurangaistus OR",
                                "MV:n rangaistus 2", "Joukkuerangaistus 2"],
                     textvariable=self.pen_type, state="readonly", width=22)\
            .grid(row=r, column=1, sticky="w", padx=4); r += 1

        ttk.Label(p, text="Rikkojana nro").grid(row=r, column=0, sticky="e")
        ttk.Entry(p, textvariable=self.pen_player, width=10).grid(row=r, column=1, sticky="w", padx=4); r += 1

        ttk.Label(p, text="Syy").grid(row=r, column=0, sticky="e")
        ttk.Entry(p, textvariable=self.pen_reason, width=24).grid(row=r, column=1, sticky="w", padx=4); r += 1

        ttk.Label(p, text="Kärsii nro (mv/joukkue)").grid(row=r, column=0, sticky="e")
        ttk.Entry(p, textvariable=self.pen_served_by, width=10).grid(row=r, column=1, sticky="w", padx=4); r += 1

        ttk.Label(p, textvariable=self.pen_preview, wraplength=560, foreground="#444")\
            .grid(row=r, column=0, columnspan=2, sticky="we", padx=2, pady=(6, 2)); r += 1

        ttk.Button(p, text="Kuuluta rangaistus (F3)", command=self.announce_penalty)\
            .grid(row=r, column=0, columnspan=2, sticky="we", pady=8)

        for v in [self.pen_team, self.pen_time, self.pen_type, self.pen_player, self.pen_reason, self.pen_served_by]:
            v.trace_add('write', lambda *_: self._build_penalty_preview())
        self._build_penalty_preview()

        # --- MV-vaihto ---
        mvv = ttk.Frame(tabs)
        tabs.add(mvv, text="MV-vaihto (F4)")

        self.gc_team = tk.StringVar(value="Koti")
        self.gc_time = tk.StringVar(value="00:00")
        self.gc_out = tk.StringVar()
        self.gc_in = tk.StringVar()
        self.gc_preview = tk.StringVar(value="")

        r = 0
        ttk.Label(mvv, text="Joukkue").grid(row=r, column=0, sticky="e")
        ttk.Combobox(mvv, values=["Koti", "Vieras"], textvariable=self.gc_team, state="readonly", width=10)\
            .grid(row=r, column=1, sticky="w", padx=4, pady=4); r += 1

        ttk.Label(mvv, text="Peliaika mm:ss").grid(row=r, column=0, sticky="e")
        ttk.Entry(mvv, textvariable=self.gc_time, width=10).grid(row=r, column=1, sticky="w", padx=4); r += 1

        ttk.Label(mvv, text="Pois nro").grid(row=r, column=0, sticky="e")
        ttk.Entry(mvv, textvariable=self.gc_out, width=10).grid(row=r, column=1, sticky="w", padx=4); r += 1

        ttk.Label(mvv, text="Sisään nro").grid(row=r, column=0, sticky="e")
        ttk.Entry(mvv, textvariable=self.gc_in, width=10).grid(row=r, column=1, sticky="w", padx=4); r += 1

        ttk.Label(mvv, textvariable=self.gc_preview, wraplength=560, foreground="#444")\
            .grid(row=r, column=0, columnspan=2, sticky="we", padx=2, pady=(6, 2)); r += 1

        ttk.Button(mvv, text="Kuuluta MV-vaihto (F4)", command=self.announce_goalie_change)\
            .grid(row=r, column=0, columnspan=2, sticky="we", pady=8)

        for v in [self.gc_team, self.gc_time, self.gc_out, self.gc_in]:
            v.trace_add('write', lambda *_: self._build_gc_preview())
        self._build_gc_preview()

        # --- Torjunnat ---
        t = ttk.Frame(tabs)
        tabs.add(t, text="Torjunnat")

        self.sv_period = tk.StringVar(value="1. erä")
        self.sv_home_gk = tk.StringVar()
        self.sv_home_saves = tk.StringVar()
        self.sv_away_gk = tk.StringVar()
        self.sv_away_saves = tk.StringVar()
        self.sv_preview = tk.StringVar(value="")

        r = 0
        ttk.Label(t, text="Jakso").grid(row=r, column=0, sticky="e")
        ttk.Combobox(t, values=["1. erä", "2. erä", "3. erä", "Jatkoaika"], textvariable=self.sv_period, state="readonly", width=12)\
            .grid(row=r, column=1, sticky="w", padx=4, pady=4); r += 1

        ttk.Label(t, text="Koti MV (nimi)").grid(row=r, column=0, sticky="e")
        ttk.Entry(t, textvariable=self.sv_home_gk, width=24).grid(row=r, column=1, sticky="w", padx=4); r += 1

        ttk.Label(t, text="Koti torjunnat").grid(row=r, column=0, sticky="e")
        ttk.Entry(t, textvariable=self.sv_home_saves, width=8).grid(row=r, column=1, sticky="w", padx=4); r += 1

        ttk.Label(t, text="Vieras MV (nimi)").grid(row=r, column=0, sticky="e")
        ttk.Entry(t, textvariable=self.sv_away_gk, width=24).grid(row=r, column=1, sticky="w", padx=4); r += 1

        ttk.Label(t, text="Vieras torjunnat").grid(row=r, column=0, sticky="e")
        ttk.Entry(t, textvariable=self.sv_away_saves, width=8).grid(row=r, column=1, sticky="w", padx=4); r += 1

        ttk.Label(t, textvariable=self.sv_preview, wraplength=560, foreground="#444")\
            .grid(row=r, column=0, columnspan=2, sticky="we", padx=2, pady=(6, 2)); r += 1

        ttk.Button(t, text="Kuuluta torjunnat", command=self.announce_saves)\
            .grid(row=r, column=0, columnspan=2, sticky="we", pady=8)

        for v in [self.sv_period, self.sv_home_gk, self.sv_home_saves, self.sv_away_gk, self.sv_away_saves]:
            v.trace_add('write', lambda *_: self._build_sv_preview())
        self._build_sv_preview()

        # Alareuna: loki
        bottom = ttk.LabelFrame(root, text="Tapahtumaloki")
        bottom.pack(fill=tk.BOTH, expand=True, pady=(6, 0))
        self.log_text = tk.Text(bottom, height=10)
        self.log_text.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)
        bf = ttk.Frame(root)
        bf.pack(fill=tk.X, pady=6)
        ttk.Button(bf, text="Tallenna loki CSV", command=self.save_log_csv).pack(side=tk.LEFT)

        self._refresh_rosters()

    def _bind_hotkeys(self):
        self.bind('<F1>', lambda e: self.test_voice())
        self.bind('<F2>', lambda e: self.announce_goal())
        self.bind('<F3>', lambda e: self.announce_penalty())
        self.bind('<F4>', lambda e: self.announce_goalie_change())

    # ----- CSV-lataukset -----
    def load_home_csv(self):
        path = filedialog.askopenfilename(title="Valitse KOTI CSV", filetypes=[("CSV files", "*.csv"), ("All files", "*.*")])
        if not path:
            return
        try:
            n = self.home.load_csv(path)
            self.home.name = self.home_name_var.get().strip() or "Koti"
            self._refresh_rosters()
            messagebox.showinfo(APP_TITLE, f"Koti-kokoonpano ladattu: {n} pelaajaa.")
        except Exception as e:
            messagebox.showerror(APP_TITLE, f"Virhe CSV: {e}")

    def load_away_csv(self):
        path = filedialog.askopenfilename(title="Valitse VIERAS CSV", filetypes=[("CSV files", "*.csv"), ("All files", "*.*")])
        if not path:
            return
        try:
            n = self.away.load_csv(path)
            self.away.name = self.away_name_var.get().strip() or "Vieras"
            self._refresh_rosters()
            messagebox.showinfo(APP_TITLE, f"Vieras-kokoonpano ladattu: {n} pelaajaa.")
        except Exception as e:
            messagebox.showerror(APP_TITLE, f"Virhe CSV: {e}")

    def _refresh_rosters(self):
        query = (self.search_var.get() or "").strip().lower()

        def fill(lb: tk.Listbox, team: Team):
            lb.delete(0, tk.END)
            for num in sorted(team.roster.keys(), key=lambda x: (len(x), x)):
                rec = team.roster[num]
                line = f"{num} — {rec['name']}" + (f" ({rec['pos']})" if rec['pos'] else "")
                if query and query not in line.lower():
                    continue
                lb.insert(tk.END, line)

        fill(self.home_list, self.home)
        fill(self.away_list, self.away)

    # ----- Esikatselut -----
    def _build_goal_preview(self):
        team_key = self.goal_team.get()
        team = self._team_obj(team_key)
        team_name = self.home_name_var.get().strip() if team_key == "Koti" else self.away_name_var.get().strip()

        try:
            order_num = int(self.goal_order.get())
        except Exception:
            order_num = None

        gtime = mmss(self.goal_time.get())
        gtype = self.goal_type.get()
        sc = (self.goal_scorer.get() or "").strip()
        a1 = (self.goal_a1.get() or "").strip()
        a2 = (self.goal_a2.get() or "").strip()

        def pp(num):
            return f"numero {num} {team.name_by_number(num)}" if num else ""

        parts = []
        prefix = f"{team_name} {ordinal_fi(order_num)} maali".strip()
        if gtype in ("Ylivoima", "Alivoima"):
            prefix += " " + ("ylivoimalla" if gtype == "Ylivoima" else "alivoimalla")
        parts.append(prefix + ",")

        if sc:
            parts.append(f"maalintekijä {pp(sc)},")

        assists = [x for x in [pp(a1), pp(a2)] if x]
        if assists:
            parts.append(("syöttäjä " if len(assists) == 1 else "syöttäjät ") + " ja ".join(assists) + ",")

        parts.append(f"aika {gtime}.")
        self.goal_preview.set(" ".join(parts))

    def _build_penalty_preview(self):
        team_key = self.pen_team.get()
        team = self._team_obj(team_key)
        team_name = self.home_name_var.get().strip() if team_key == "Koti" else self.away_name_var.get().strip()

        ptime = mmss(self.pen_time.get())
        ptype = self.pen_type.get()
        pnum = (self.pen_player.get() or "").strip()
        reason = (self.pen_reason.get() or "").strip()
        served = (self.pen_served_by.get() or "").strip()

        def nm(num):
            return f"numero {num} {team.name_by_number(num)}" if num else "tuntematon pelaaja"

        if ptype == "Pieni 2min":
            text = f"{team_name}, {nm(pnum)}, 2 minuuttia, syy {reason}, aika {ptime}."
        elif ptype == "Pieni + Käytös 2+10":
            extra = f", kahden minuutin rangaistuksen kärsii {nm(served)}" if served else ""
            text = f"{team_name}, {nm(pnum)}, 2 minuuttia ja käytösrangaistus, syy {reason}, aika {ptime}{extra}."
        elif ptype == "Iso + PR 5+PR":
            extra = f", rangaistuksen kärsii {nm(served)}" if served else ""
            text = f"{team_name}, {nm(pnum)}, viisi minuuttia ja pelirangaistus, syy {reason}{extra}, aika {ptime}."
        elif ptype == "Ottelurangaistus OR":
            extra = f", rangaistuksen kärsii {nm(served)}" if served else ""
            text = f"{team_name}, {nm(pnum)}, ottelurangaistus, syy {reason}{extra}, aika {ptime}."
        elif ptype == "MV:n rangaistus 2":
            extra = f", rangaistuksen kärsii {nm(served)}" if served else ""
            text = f"{team_name}, {nm(pnum)}, 2 minuuttia, syy {reason}{extra}, aika {ptime}."
        elif ptype == "Joukkuerangaistus 2":
            extra = f", rangaistuksen kärsii {nm(served)}" if served else ""
            text = f"{team_name}, kahden minuutin joukkuerangaistus, syy {reason}{extra}, aika {ptime}."
        else:
            text = f"{team_name}, rangaistus, syy {reason}, aika {ptime}."

        self.pen_preview.set(text)

    def _build_gc_preview(self):
        team_key = self.gc_team.get()
        team = self._team_obj(team_key)
        team_name = self.home_name_var.get().strip() if team_key == "Koti" else self.away_name_var.get().strip()

        gctime = mmss(self.gc_time.get())
        outn = (self.gc_out.get() or "").strip()
        inn = (self.gc_in.get() or "").strip()
        outp = team.name_by_number(outn) if outn else ""
        inp = team.name_by_number(inn) if inn else ""
        text = (f"{team_name} vaihtaa maalivahtia. "
                f"Maalilta pois numero {outn} {outp} ja maalille numero {inn} {inp}. "
                f"Aika {gctime}.")
        self.gc_preview.set(text)

    def _build_sv_preview(self):
        period = (self.sv_period.get() or "").strip()
        hgk = (self.sv_home_gk.get() or "").strip()
        hs = (self.sv_home_saves.get() or "0").strip()
        agk = (self.sv_away_gk.get() or "").strip()
        aS = (self.sv_away_saves.get() or "0").strip()
        hname = self.home_name_var.get().strip() or "Koti"
        aname = self.away_name_var.get().strip() or "Vieras"
        text = (f"Maalivahtien torjunnat {period.lower()}: "
                f"{hname} maalivahti {hgk} {hs} torjuntaa, "
                f"{aname} maalivahti {agk} {aS} torjuntaa.")
        self.sv_preview.set(text)

    # ----- Kuulutusnapit -----
    def announce_goal(self):
        text = self.goal_preview.get().strip()
        if text:
            self.ann.say(text)
            self._log("MAALI", text)

    def announce_penalty(self):
        text = self.pen_preview.get().strip()
        if text:
            self.ann.say(text)
            self._log("RANGAISTUS", text)

    def announce_goalie_change(self):
        text = self.gc_preview.get().strip()
        if text:
            self.ann.say(text)
            self._log("MV-VAIHTO", text)

    def announce_saves(self):
        text = self.sv_preview.get().strip()
        if text:
            self.ann.say(text)
            self._log("TORJUNNAT", text)

    # ----- Ennen ottelua -----
    def announce_respect_game(self):
        text = (
            "Suomen Jääkiekkoliiton Kunnioita Peliä –vala muistuttaa kunnioittamaan "
            "Kiekkoperheen kaikkia jäseniä: pelaajia, valmentajia, tuomareita ja vanhempia. "
            "Pelin kunnioittamisessa on kyse hyvästä käytöksestä – siitä että annat kaikkesi oman "
            "joukkueesi puolesta, mutta kunnioitat silti vastustajaa. "
            "Muista kunnioitus myös katsomossa. Käyttäydy hallilla, kuten sen ulkopuolella. "
            "Ole esimerkki."
        )
        self.ann.say(text)
        self._log("KUNNIOITA PELIÄ", text)

    def announce_safety(self):
        text = (
            "Arvoisa yleisö, jääkiekko on nopea peli. Muistakaa seurata tapahtumia jäällä "
            "ja varoa katsomoon lentäviä kiekkoja."
        )
        self.ann.say(text)
        self._log("TURVAKUULUTUS", text)

    def announce_lineups(self):
        if not self.away.roster and not self.home.roster:
            messagebox.showwarning(APP_TITLE, "Lataa ensin kokoonpanot CSV-tiedostoista.")
            return
        vname = self.away_name_var.get().strip() or "Vieras"
        hname = self.home_name_var.get().strip() or "Koti"

        def sorted_nums(team: Team, pick_mv: bool):
            nums = [n for n, r in team.roster.items()
                    if (r.get("pos", "").upper() in ("MV", "G", "GK")) == pick_mv]
            nums.sort(key=lambda x: (len(x), x))
            return nums

        v_mg = sorted_nums(self.away, True)
        v_fp = sorted_nums(self.away, False)
        h_mg = sorted_nums(self.home, True)
        h_fp = sorted_nums(self.home, False)

        parts = ["Joukkueiden kokoonpanot ovat:",
                 f"Vierasjoukkue {vname}."]
        if v_mg:
            parts.append(f"maalivahdit {join_players(self.away, v_mg)}.")
        if v_fp:
            parts.append(f"kenttäpelaajat {join_players(self.away, v_fp)}.")
        parts.append(f"Kotijoukkue {hname}.")
        if h_mg:
            parts.append(f"maalivahdit {join_players(self.home, h_mg)}.")
        if h_fp:
            parts.append(f"kenttäpelaajat {join_players(self.home, h_fp)}.")

        text = " ".join(parts)
        self.ann.say(text)
        self._log("KOKOONPANOT", text)

    # ----- Yleiset -----
    def _log(self, etype: str, text: str, payload: dict | None = None):
        ts = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        self.event_log.append((ts, etype, payload or {}))
        self.log_text.insert(tk.END, f"[{ts}] {etype}: {text}\n")
        self.log_text.see(tk.END)

    def save_log_csv(self):
        if not self.event_log:
            messagebox.showinfo(APP_TITLE, "Ei tallennettavaa.")
            return
        path = filedialog.asksaveasfilename(title="Tallenna loki CSV", defaultextension=".csv",
                                            filetypes=[("CSV files", "*.csv")])
        if not path:
            return
        try:
            with open(path, "w", newline="", encoding="utf-8") as f:
                w = csv.writer(f, delimiter=';')
                w.writerow(["timestamp", "type", "payload_json"])
                for ts, etype, payload in self.event_log:
                    w.writerow([ts, etype, json.dumps(payload, ensure_ascii=False)])
            messagebox.showinfo(APP_TITLE, f"Tallennettu: {os.path.basename(path)}")
        except Exception as e:
            messagebox.showerror(APP_TITLE, f"Tallennus epäonnistui: {e}")

    def test_voice(self):
        self.ann.say("Tervetuloa otteluun. Tämä on kuulutuksen testaus.")

# ----- Pikanäppäimet -----
    def _bind_hotkeys(self):
        self.bind("<F1>", lambda e: self.test_voice())
        self.bind("<F2>", lambda e: self.announce_goal())
        self.bind("<F3>", lambda e: self.announce_penalty())
        self.bind("<F4>", lambda e: self.announce_goalie_change())

# ----- Main -----
if __name__ == "__main__":
    App().mainloop()
