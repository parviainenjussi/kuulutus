#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import csv
import json
import os
import tempfile
import asyncio
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from datetime import datetime

# Edge-TTS (online, Neural)
import edge_tts

APP_TITLE = "Kuulutus (Edge-TTS, ohjeiden mukaiset fraasit)"

FI_VOICES = ["fi-FI-SelmaNeural", "fi-FI-ArttuNeural"]  # Arttu ei toimi kaikissa verkoissa – Selma varmin

# ---------------- Util ----------------
ORDINALS = {
    1: "ensimmäinen", 2: "toinen", 3: "kolmas", 4: "neljäs",
    5: "viides", 6: "kuudes", 7: "seitsemäs", 8: "kahdeksas",
    9: "yhdeksäs", 10: "kymmenes", 11: "yhdestoista", 12: "kahdestoista",
}

def ord_fi(n):
    return ORDINALS.get(n, f"{n}.")  # jos yli sanaston, käytä n.

def mmss(text):
    t = (text or "").strip()
    return t if t else "00:00"

def join_players(team, nums):
    parts = []
    for n in nums:
        n = str(n)
        name = team.name_by_number(n)
        parts.append(f"numero {n} {name}")
    return ", ".join(parts)

# ---------------- Team ----------------
class Team:
    def __init__(self, name=""):
        self.name = name
        self.roster = {}  # numero -> {name, pos}
        self.goal_count = 0  # maalin järjestys kuulutusta varten

    def load_csv(self, path: str):
        count = 0
        with open(path, "r", encoding="utf-8-sig") as f:
            for raw in f:
                raw = raw.strip()
                if not raw:
                    continue
                if ";" not in raw and "," in raw:
                    raw = raw.replace(",", ";")
                parts = [p.strip() for p in raw.split(";")]
                if len(parts) < 2:
                    continue
                num, name = parts[0], parts[1]
                pos = parts[2] if len(parts) > 2 else ""
                if not num:
                    continue
                self.roster[num] = {"name": name, "pos": pos}
                count += 1
        return count

    def name_by_number(self, num: str) -> str:
        p = self.roster.get(str(num))
        return p["name"] if p else f"#{num}"

# --------------- Announcer (Edge-TTS) ---------------
class Announcer:
    def __init__(self):
        self.voice = FI_VOICES[0]
        self.rate = "+0%"     # -50..+50 %
        self.volume = "+0%"

    def set_voice(self, voice):     self.voice = voice or self.voice
    def set_rate(self, pct):        self.rate = f"{'+' if pct>=0 else ''}{max(-50,min(50,int(pct)))}%"
    def set_volume(self, pct):      self.volume = f"{'+' if pct>=0 else ''}{max(-50,min(50,int(pct)))}%"

    async def _synth(self, text, out_path, voice_override=None):
        communicate = edge_tts.Communicate(
            text, voice=voice_override or self.voice, rate=self.rate, volume=self.volume
        )
        await communicate.save(out_path)

    def say(self, text: str):
        text = (text or "").strip()
        if not text:
            return
        tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".mp3")
        tmp_path = tmp.name
        tmp.close()
        try:
            try:
                asyncio.run(self._synth(text, tmp_path))
            except Exception:
                # Fallback Selmaan jos muu ääni ei toimi
                if self.voice != "fi-FI-SelmaNeural":
                    asyncio.run(self._synth(text, tmp_path, voice_override="fi-FI-SelmaNeural"))
                else:
                    raise
            # Soita oletussoittimella (Media Player tms.)
            os.startfile(tmp_path)
        except Exception as e:
            print("TTS-virhe:", e)

# --------------- App -------------------
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(APP_TITLE)
        self.geometry("1220x870")

        self.ann = Announcer()
        self.home = Team("Koti")
        self.away = Team("Vieras")
        self.event_log = []

        self._build_ui()
        self._bind_hotkeys()


    # ---------- UI ----------
    def _build_ui(self):
        root = ttk.Frame(self); root.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)



        # Ylärivi
        top = ttk.Frame(root); top.pack(fill=tk.X)
        self.home_name_var = tk.StringVar(value="Koti")
        self.away_name_var = tk.StringVar(value="Vieras")
        ttk.Label(top, text="Koti").grid(row=0, column=0, sticky="w")
        ttk.Entry(top, textvariable=self.home_name_var, width=20).grid(row=0, column=1, padx=4)
        ttk.Button(top, text="Lataa koti CSV", command=self.load_home_csv).grid(row=0, column=2, padx=4)
        ttk.Label(top, text="Vieras").grid(row=0, column=3, sticky="w", padx=(16,4))
        ttk.Entry(top, textvariable=self.away_name_var, width=20).grid(row=0, column=4, padx=4)
        ttk.Button(top, text="Lataa vieras CSV", command=self.load_away_csv).grid(row=0, column=5, padx=4)
        ttk.Button(top, text="Testiääni (F1)", command=self.test_voice).grid(row=0, column=6, padx=(16,4))

        # Ääni
        voicef = ttk.LabelFrame(root, text="Ääni (Edge-TTS)"); voicef.pack(fill=tk.X, pady=6)
        ttk.Label(voicef, text="Ääni").grid(row=0, column=0, sticky="w")
        self.voice_combo = ttk.Combobox(voicef, state="readonly", values=FI_VOICES, width=28)
        self.voice_combo.set(FI_VOICES[0])
        self.voice_combo.grid(row=0, column=1, sticky="we", padx=6)
        ttk.Button(voicef, text="Aseta", command=lambda: self.ann.set_voice(self.voice_combo.get())).grid(row=0, column=2, padx=6)
        ttk.Label(voicef, text="Nopeus").grid(row=1, column=0, sticky="w", pady=(6,0))
        self.rate_scale = tk.Scale(voicef, from_=-50, to=50, orient=tk.HORIZONTAL, command=lambda v: self.ann.set_rate(int(float(v))))
        self.rate_scale.set(0); self.rate_scale.grid(row=1, column=1, sticky="we", padx=6)
        ttk.Label(voicef, text="Voimakkuus").grid(row=2, column=0, sticky="w", pady=(6,0))
        self.vol_scale = tk.Scale(voicef, from_=-50, to=50, orient=tk.HORIZONTAL, command=lambda v: self.ann.set_volume(int(float(v))))
        self.vol_scale.set(0); self.vol_scale.grid(row=2, column=1, sticky="we", padx=6)
        voicef.columnconfigure(1, weight=1)

        # _build_ui():ssa, heti ääniosuuden jälkeen esim. ennen 'mid = ...'
        pre_tabs = ttk.Notebook(root)
        pre_tabs.pack(fill=tk.X, pady=(6, 0))

        pre = ttk.Frame(pre_tabs)
        pre_tabs.add(pre, text="Ennen ottelua")

        ttk.Button(pre, text="Kunnioita peliä",
                   command=self.announce_respect_game).grid(row=0, column=0, padx=6, pady=6, sticky="w")
        ttk.Button(pre, text="Kokoonpanot (vieras → koti)",
                   command=self.announce_lineups).grid(row=0, column=1, padx=6, pady=6, sticky="w")
        ttk.Button(pre, text="Turvakuulutus (kiekot katsomoon)",
                   command=self.announce_safety).grid(row=0, column=2, padx=6, pady=6, sticky="w")

        mid = ttk.Frame(root); mid.pack(fill=tk.BOTH, expand=True)

        # Rosterit
        left = ttk.LabelFrame(mid, text="Kokoonpanot"); left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0,6))
        self.search_var = tk.StringVar()
        ttk.Entry(left, textvariable=self.search_var).pack(fill=tk.X, padx=6, pady=(6,0))
        self.search_var.trace_add('write', lambda *_: self._refresh_rosters())
        ttk.Label(left, text="Koti").pack(anchor="w", padx=6, pady=(6,0))
        self.home_list = tk.Listbox(left, exportselection=False); self.home_list.pack(fill=tk.BOTH, expand=True, padx=6)
        ttk.Label(left, text="Vieras").pack(anchor="w", padx=6, pady=(6,0))
        self.away_list = tk.Listbox(left, exportselection=False); self.away_list.pack(fill=tk.BOTH, expand=True, padx=6, pady=(0,6))

        # Välilehdet
        tabs = ttk.Notebook(mid); tabs.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        # --- Maali ---
        g = ttk.Frame(tabs); tabs.add(g, text="Maali (F2)")
        self.goal_team = tk.StringVar(value="Koti")
        self.goal_order = tk.StringVar()  # monesko maali
        self.goal_time = tk.StringVar(value="00:00")
        self.goal_type = tk.StringVar(value="Tasaviisikot")  # Tasaviisikot | Ylivoima | Alivoima | Tyhjiin
        self.goal_score = tk.StringVar(value="1-0")
        self.goal_scorer = tk.StringVar()
        self.goal_a1 = tk.StringVar()
        self.goal_a2 = tk.StringVar()

        r=0
        ttk.Label(g, text="Joukkue").grid(row=r, column=0, sticky="e"); ttk.Combobox(g, values=["Koti","Vieras"], textvariable=self.goal_team, state="readonly", width=10).grid(row=r, column=1, sticky="w", padx=4, pady=4); r+=1
        ttk.Label(g, text="Monesko maali").grid(row=r, column=0, sticky="e")
        ttk.Entry(g, textvariable=self.goal_order, width=8).grid(row=r, column=1, sticky="w", padx=4);
        r += 1
        ttk.Label(g, text="Peliaika mm:ss").grid(row=r, column=0, sticky="e"); ttk.Entry(g, textvariable=self.goal_time, width=8).grid(row=r, column=1, sticky="w", padx=4); r+=1
        ttk.Label(g, text="Tyyppi").grid(row=r, column=0, sticky="e"); ttk.Combobox(g, values=["Tasaviisikot","Ylivoima","Alivoima","Tyhjiin"], textvariable=self.goal_type, state="readonly").grid(row=r, column=1, sticky="w", padx=4); r+=1
        # ttk.Label(g, text="Tilanne").grid(row=r, column=0, sticky="e"); ttk.Entry(g, textvariable=self.goal_score, width=8).grid(row=r, column=1, sticky="w", padx=4); r+=1
        ttk.Label(g, text="Maalintekijä nro").grid(row=r, column=0, sticky="e"); ttk.Entry(g, textvariable=self.goal_scorer, width=8).grid(row=r, column=1, sticky="w", padx=4); r+=1
        ttk.Label(g, text="Syöttäjä 1 nro").grid(row=r, column=0, sticky="e"); ttk.Entry(g, textvariable=self.goal_a1, width=8).grid(row=r, column=1, sticky="w", padx=4); r+=1
        ttk.Label(g, text="Syöttäjä 2 nro").grid(row=r, column=0, sticky="e"); ttk.Entry(g, textvariable=self.goal_a2, width=8).grid(row=r, column=1, sticky="w", padx=4); r+=1
        ttk.Button(g, text="Kuuluta maali (F2)", command=self.announce_goal).grid(row=r, column=0, columnspan=2, sticky="we", pady=8)
        for c in range(2): g.columnconfigure(c, weight=1)

        # --- Rangaistus ---
        p = ttk.Frame(tabs); tabs.add(p, text="Rangaistus (F3)")
        self.pen_team = tk.StringVar(value="Koti")
        self.pen_time = tk.StringVar(value="00:00")
        self.pen_type = tk.StringVar(value="Pieni 2min")  # 2, 2+10, 5+PR, OR, MV 2, Joukkuerangaistus 2
        self.pen_player = tk.StringVar()
        self.pen_reason = tk.StringVar(value="Koukkaaminen")
        self.pen_served_by = tk.StringVar()  # mv/joukkuerangaistuksen kärsijä
        r=0
        ttk.Label(p, text="Joukkue").grid(row=r, column=0, sticky="e"); ttk.Combobox(p, values=["Koti","Vieras"], textvariable=self.pen_team, state="readonly", width=10).grid(row=r, column=1, sticky="w", padx=4, pady=4); r+=1
        ttk.Label(p, text="Peliaika mm:ss").grid(row=r, column=0, sticky="e"); ttk.Entry(p, textvariable=self.pen_time, width=8).grid(row=r, column=1, sticky="w", padx=4); r+=1
        ttk.Label(p, text="Tyyppi").grid(row=r, column=0, sticky="e"); ttk.Combobox(p, values=["Pieni 2min", "Pieni + Käytös 2+10", "Iso + PR 5+PR", "Ottelurangaistus OR", "MV:n rangaistus 2", "Joukkuerangaistus 2"], textvariable=self.pen_type, state="readonly", width=24).grid(row=r, column=1, sticky="w", padx=4); r+=1
        ttk.Label(p, text="Rikkojana nro").grid(row=r, column=0, sticky="e"); ttk.Entry(p, textvariable=self.pen_player, width=8).grid(row=r, column=1, sticky="w", padx=4); r+=1
        ttk.Label(p, text="Syy").grid(row=r, column=0, sticky="e"); ttk.Entry(p, textvariable=self.pen_reason, width=28).grid(row=r, column=1, sticky="we", padx=4); r+=1
        ttk.Label(p, text="Kärsijä nro (mv/joukkue)").grid(row=r, column=0, sticky="e"); ttk.Entry(p, textvariable=self.pen_served_by, width=8).grid(row=r, column=1, sticky="w", padx=4); r+=1
        ttk.Button(p, text="Kuuluta rangaistus (F3)", command=self.announce_penalty).grid(row=r, column=0, columnspan=2, sticky="we", pady=8)
        for c in range(2): p.columnconfigure(c, weight=1)

        # --- MV-vaihto ---
        mvv = ttk.Frame(tabs); tabs.add(mvv, text="MV-vaihto (F4)")
        self.gc_team = tk.StringVar(value="Koti")
        self.gc_time = tk.StringVar(value="00:00")
        self.gc_out = tk.StringVar()
        self.gc_in = tk.StringVar()
        r=0
        ttk.Label(mvv, text="Joukkue").grid(row=r, column=0, sticky="e"); ttk.Combobox(mvv, values=["Koti","Vieras"], textvariable=self.gc_team, state="readonly", width=10).grid(row=r, column=1, sticky="w", padx=4, pady=4); r+=1
        ttk.Label(mvv, text="Peliaika mm:ss").grid(row=r, column=0, sticky="e"); ttk.Entry(mvv, textvariable=self.gc_time, width=8).grid(row=r, column=1, sticky="w", padx=4); r+=1
        ttk.Label(mvv, text="Pois (nro)").grid(row=r, column=0, sticky="e"); ttk.Entry(mvv, textvariable=self.gc_out, width=8).grid(row=r, column=1, sticky="w", padx=4); r+=1
        ttk.Label(mvv, text="Sisään (nro)").grid(row=r, column=0, sticky="e"); ttk.Entry(mvv, textvariable=self.gc_in, width=8).grid(row=r, column=1, sticky="w", padx=4); r+=1
        ttk.Button(mvv, text="Kuuluta MV-vaihto (F4)", command=self.announce_goalie_change).grid(row=r, column=0, columnspan=2, sticky="we", pady=8)
        for c in range(2): mvv.columnconfigure(c, weight=1)

        # --- Torjunnat ---
        t = ttk.Frame(tabs); tabs.add(t, text="Torjunnat")
        self.sv_period = tk.StringVar(value="1. erä")
        self.sv_home_gk = tk.StringVar()
        self.sv_home_saves = tk.StringVar()
        self.sv_away_gk = tk.StringVar()
        self.sv_away_saves = tk.StringVar()
        r=0
        ttk.Label(t, text="Jakso").grid(row=r, column=0, sticky="e"); ttk.Combobox(t, values=["1. erä","2. erä","3. erä","Jatkoaika"], textvariable=self.sv_period, state="readonly", width=12).grid(row=r, column=1, sticky="w", padx=4, pady=4); r+=1
        ttk.Label(t, text="Koti MV (nimi)").grid(row=r, column=0, sticky="e"); ttk.Entry(t, textvariable=self.sv_home_gk, width=24).grid(row=r, column=1, sticky="w", padx=4); r+=1
        ttk.Label(t, text="Koti torjunnat").grid(row=r, column=0, sticky="e"); ttk.Entry(t, textvariable=self.sv_home_saves, width=8).grid(row=r, column=1, sticky="w", padx=4); r+=1
        ttk.Label(t, text="Vieras MV (nimi)").grid(row=r, column=0, sticky="e"); ttk.Entry(t, textvariable=self.sv_away_gk, width=24).grid(row=r, column=1, sticky="w", padx=4); r+=1
        ttk.Label(t, text="Vieras torjunnat").grid(row=r, column=0, sticky="e"); ttk.Entry(t, textvariable=self.sv_away_saves, width=8).grid(row=r, column=1, sticky="w", padx=4); r+=1
        ttk.Button(t, text="Kuuluta torjunnat", command=self.announce_saves).grid(row=r, column=0, columnspan=2, sticky="we", pady=8)
        for c in range(2): t.columnconfigure(c, weight=1)

        # Loki
        bottom = ttk.LabelFrame(root, text="Tapahtumaloki"); bottom.pack(fill=tk.BOTH, expand=True, pady=(6,0))
        self.log_text = tk.Text(bottom, height=10); self.log_text.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)
        bf = ttk.Frame(root); bf.pack(fill=tk.X, pady=6)
        ttk.Button(bf, text="Tallenna loki CSV", command=self.save_log_csv).pack(side=tk.LEFT)

        self._refresh_rosters()

    def _bind_hotkeys(self):
        self.bind("<F1>", lambda e: self.test_voice())
        self.bind("<F2>", lambda e: self.announce_goal())
        self.bind("<F3>", lambda e: self.announce_penalty())
        self.bind("<F4>", lambda e: self.announce_goalie_change())

    # ---------- CSV ----------
    def load_home_csv(self):
        path = filedialog.askopenfilename(title="Valitse KOTI CSV", filetypes=[("CSV files","*.csv"),("All files","*.*")])
        if not path: return
        try:
            n = self.home.load_csv(path); self.home.goal_count = 0
            self._refresh_rosters()
            messagebox.showinfo(APP_TITLE, f"Koti-kokoonpano ladattu: {n} pelaajaa.")
        except Exception as e:
            messagebox.showerror(APP_TITLE, f"Virhe CSV: {e}")

    def load_away_csv(self):
        path = filedialog.askopenfilename(title="Valitse VIERAS CSV", filetypes=[("CSV files","*.csv"),("All files","*.*")])
        if not path: return
        try:
            n = self.away.load_csv(path); self.away.goal_count = 0
            self._refresh_rosters()
            messagebox.showinfo(APP_TITLE, f"Vieras-kokoonpano ladattu: {n} pelaajaa.")
        except Exception as e:
            messagebox.showerror(APP_TITLE, f"Virhe CSV: {e}")

    def _refresh_rosters(self):
        query = self.search_var.get().strip().lower()
        def fill(lb, team):
            lb.delete(0, tk.END)
            for num in sorted(team.roster.keys(), key=lambda x: (len(x), x)):
                rec = team.roster[num]; line = f"{num} — {rec['name']}" + (f" ({rec['pos']})" if rec['pos'] else "")
                if query and query not in line.lower(): continue
                lb.insert(tk.END, line)
        fill(self.home_list, self.home); fill(self.away_list, self.away)

    # ---------- Helpers ----------
    def _team_obj(self, which): return self.home if which=="Koti" else self.away
    def _team_name(self, which): return self.home_name_var.get().strip() if which=="Koti" else self.away_name_var.get().strip()
    def _player(self, team, num): num=str(num).strip(); return (num, team.name_by_number(num)) if num else ("", "")

    def _log(self, etype, text, payload=None):
        ts = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        self.event_log.append((ts, etype, payload or {}))
        self.log_text.insert(tk.END, f"[{ts}] {etype}: {text}\n")
        self.log_text.see(tk.END)

    # ---------- Announcements (ohjeiden mukaiset) ----------
    def announce_goal(self):
        team_key = self.goal_team.get()
        team = self._team_obj(team_key)
        team_name = self._team_name(team_key)

        # Monesko maali (käyttäjän syöttämä)
        try:
            order_num = int(self.goal_order.get())
        except Exception:
            order_num = None

        # Ordinaali suomeksi
        ORDINALS = {
            1: "ensimmäinen", 2: "toinen", 3: "kolmas", 4: "neljäs",
            5: "viides", 6: "kuudes", 7: "seitsemäs", 8: "kahdeksas",
            9: "yhdeksäs", 10: "kymmenes", 11: "yhdestoista", 12: "kahdestoista",
        }
        jarjestys = ORDINALS.get(order_num, f"{order_num}.") if order_num else ""

        gtime = (self.goal_time.get() or "00:00").strip()
        gtype = self.goal_type.get()
        sc = self.goal_scorer.get().strip()
        a1 = self.goal_a1.get().strip()
        a2 = self.goal_a2.get().strip()

        def player_phrase(num):
            if not num: return ""
            name = team.name_by_number(num)
            return f"numero {num} {name}"

        parts = []
        # ”___ [järjestys] maali (ylivoimalla/alivoimalla)”
        prefix = f"{team_name} {jarjestys} maali".strip()
        if gtype in ("Ylivoima", "Alivoima"):
            prefix += " " + ("ylivoimalla" if gtype == "Ylivoima" else "alivoimalla")
        parts.append(prefix + ",")

        # ”maalintekijä …,”
        if sc:
            parts.append(f"maalintekijä {player_phrase(sc)},")

        # syöttäjät
        assists = [p for p in [player_phrase(a1), player_phrase(a2)] if p]
        if assists:
            if len(assists) == 1:
                parts.append(f"syöttäjä {assists[0]},")
            else:
                parts.append(f"syöttäjät {assists[0]} ja {assists[1]},")

        # aika
        parts.append(f"aika {gtime}.")

        text = " ".join(parts)
        self.ann.say(text)
        self._log("MAALI", text, {
            "team": team_name, "order": order_num, "type": gtype,
            "scorer": sc, "a1": a1, "a2": a2, "time": gtime
        })

    def announce_penalty(self):
        team_key = self.pen_team.get()
        team = self._team_obj(team_key)
        team_name = self._team_name(team_key)
        ptime = mmss(self.pen_time.get())
        ptype = self.pen_type.get()
        pnum, pname = self._player(team, self.pen_player.get())
        reason = (self.pen_reason.get() or "").strip()
        served_num, served_name = self._player(team, self.pen_served_by.get())

        # E) Rangaistukset – fraasimuodot
        # 1) 2 min: ”___, #11 PP, 2 minuuttia, syy ”…”, aika 11:15”
        # 2) 2+10: ”___, #11 PP, 2 minuuttia ja käytösrangaistus, syy ”…”, aika …, kahden minuutin rangaistuksen kärsii #22 JJ”
        # 3) 5+PR: ”___, #11 PP, viisi minuuttia ja pelirangaistus, syy ”…”, rangaistuksen kärsii #22 JJ, aika …”
        # 4) OR: ”___, #11 PP, ottelurangaistus, syy ”…”, rangaistuksen kärsii #22 JJ, aika …”
        # 6) MV:n rangaistus: ”___ #1 RR, 2 minuuttia, syy ”…”, rangaistuksen kärsii #22 JJ, aika …”
        # 7) Joukkuerangaistus: ”___, kahden minuutin joukkuerangaistus syy: ”…”, rangaistuksen kärsii #22 JJ, aika …”
        parts = []

        def nimi(num, name): return f"numero {num} {name}" if num else "tuntematon pelaaja"

        if ptype == "Pieni 2min":
            parts.append(f"{team_name}, {nimi(pnum, pname)}, 2 minuuttia, syy {reason}, aika {ptime}.")
        elif ptype == "Pieni + Käytös 2+10":
            # vaatii kärsijän 2-min osuudelle
            extra = f", kahden minuutin rangaistuksen kärsii {nimi(served_num, served_name)}" if served_num else ""
            parts.append(f"{team_name}, {nimi(pnum, pname)}, 2 minuuttia ja käytösrangaistus, syy {reason}, aika {ptime}{extra}.")
        elif ptype == "Iso + PR 5+PR":
            extra = f", rangaistuksen kärsii {nimi(served_num, served_name)}" if served_num else ""
            parts.append(f"{team_name}, {nimi(pnum, pname)}, viisi minuuttia ja pelirangaistus, syy {reason}{extra}, aika {ptime}.")
        elif ptype == "Ottelurangaistus OR":
            extra = f", rangaistuksen kärsii {nimi(served_num, served_name)}" if served_num else ""
            parts.append(f"{team_name}, {nimi(pnum, pname)}, ottelurangaistus, syy {reason}{extra}, aika {ptime}.")
        elif ptype == "MV:n rangaistus 2":
            # Maalivahti ei voi itse kärsiä → kärsijä pakollinen
            extra = f", rangaistuksen kärsii {nimi(served_num, served_name)}" if served_num else ""
            parts.append(f"{team_name}, {nimi(pnum, pname)}, 2 minuuttia, syy {reason}{extra}, aika {ptime}.")
        elif ptype == "Joukkuerangaistus 2":
            extra = f", rangaistuksen kärsii {nimi(served_num, served_name)}" if served_num else ""
            parts.append(f"{team_name}, kahden minuutin joukkuerangaistus, syy {reason}{extra}, aika {ptime}.")
        else:
            parts.append(f"{team_name}, rangaistus, syy {reason}, aika {ptime}.")

        text = " ".join(parts)
        self.ann.say(text)
        self._log("RANGAISTUS", text, {"team": team_name, "type": ptype, "player": pnum, "served_by": served_num,
                                       "reason": reason, "time": ptime})

    def announce_goalie_change(self):
        team_key = self.gc_team.get()
        team_name = self._team_name(team_key)
        gctime = mmss(self.gc_time.get())
        outn, outname = self._player(self._team_obj(team_key), self.gc_out.get())
        inn, inname = self._player(self._team_obj(team_key), self.gc_in.get())

        # K) 1. Vaihto: ”_____ vaihtaa maalivahtia. Maalilta pois # (nimi) ja maalille # (nimi). Aika”
        text = (f"{team_name} vaihtaa maalivahtia. "
                f"Maalilta pois numero {outn} {outname} ja maalille numero {inn} {inname}. "
                f"Aika {gctime}.")
        self.ann.say(text)
        self._log("MV-VAIHTO", text, {"team": team_name, "out": outn, "in": inn, "time": gctime})

    def announce_saves(self):
        # J) Torjunnat: ”Maalivahtien torjunnat 1./2./3. erässä / jatkoajalla: Koti #1 RR __ torjuntaa, Vieras #30 ZZ __ torjuntaa.”
        jakso = self.sv_period.get()
        hgk = (self.sv_home_gk.get() or "").strip()
        agk = (self.sv_away_gk.get() or "").strip()
        hs = (self.sv_home_saves.get() or "0").strip()
        asv = (self.sv_away_saves.get() or "0").strip()
        text = (f"Maalivahtien torjunnat {jakso.lower()}: "
                f"{self._team_name('Koti')} maalivahti {hgk} {hs} torjuntaa, "
                f"{self._team_name('Vieras')} maalivahti {agk} {asv} torjuntaa.")
        self.ann.say(text)
        self._log("TORJUNNAT", text, {"period": jakso, "home": [hgk, hs], "away": [agk, asv]})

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
        self._log("KUNNIOITA PELIÄ", text, {"when": "-01:30"})

    def announce_lineups(self):
        if not self.away.roster and not self.home.roster:
            from tkinter import messagebox
            messagebox.showwarning(APP_TITLE, "Lataa ensin kokoonpanot CSV-tiedostoista.")
            return

        visitor = self.away_name_var.get().strip() or "Vieras"
        home = self.home_name_var.get().strip() or "Koti"

        def sorted_nums(team, filt=None):
            nums = [n for n in team.roster.keys() if (filt(team.roster[n]) if filt else True)]
            nums.sort(key=lambda x: (len(x), x))
            return nums

        v_mg = sorted_nums(self.away, lambda r: r.get("pos", "").upper() in ("MV", "G", "GK"))
        v_fp = sorted_nums(self.away, lambda r: r.get("pos", "").upper() not in ("MV", "G", "GK"))
        h_mg = sorted_nums(self.home, lambda r: r.get("pos", "").upper() in ("MV", "G", "GK"))
        h_fp = sorted_nums(self.home, lambda r: r.get("pos", "").upper() not in ("MV", "G", "GK"))

        parts = []
        parts.append("Joukkueiden kokoonpanot ovat:")
        parts.append(f"Vierasjoukkue {visitor}.")
        if v_mg: parts.append(f"maalivahdit {join_players(self.away, v_mg)}.")
        if v_fp: parts.append(f"kenttäpelaajat {join_players(self.away, v_fp)}.")
        parts.append(f"Kotijoukkue {home}.")
        if h_mg: parts.append(f"maalivahdit {join_players(self.home, h_mg)}.")
        if h_fp: parts.append(f"kenttäpelaajat {join_players(self.home, h_fp)}.")

        text = " ".join(parts)
        self.ann.say(text)
        self._log("KOKOONPANOT", text, {"order": "vieras→koti"})

    def announce_safety(self):
        text = (
            "Arvoisa yleisö, jääkiekko on nopea peli. Muistakaa seurata tapahtumia jäällä "
            "ja varoa katsomoon lentäviä kiekkoja."
        )
        self.ann.say(text)
        self._log("TURVAKUULUTUS", text, {})

    # ---------- Misc ----------
    def test_voice(self):
        self.ann.say("Testiääni. Automaattinen kuulutus")

    def save_log_csv(self):
        if not self.event_log:
            messagebox.showinfo(APP_TITLE, "Ei tallennettavaa."); return
        path = filedialog.asksaveasfilename(title="Tallenna loki CSV", defaultextension=".csv", filetypes=[("CSV files","*.csv")])
        if not path: return
        try:
            with open(path, "w", newline="", encoding="utf-8") as f:
                w = csv.writer(f, delimiter=';')
                w.writerow(["timestamp","type","payload_json"])
                for ts, etype, payload in self.event_log:
                    w.writerow([ts, etype, json.dumps(payload, ensure_ascii=False)])
            messagebox.showinfo(APP_TITLE, f"Tallennettu: {os.path.basename(path)}")
        except Exception as e:
            messagebox.showerror(APP_TITLE, f"Tallennus epäonnistui: {e}")




# --------------- Main ---------------
def main():
    app = App()
    app.mainloop()

if __name__ == "__main__":
    main()
