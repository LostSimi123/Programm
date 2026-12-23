#!/usr/bin/env python3
"""ModPack Converter: Mod-.jar -> Resourcepack. Liest nur, führt nie Mod-Code aus."""
import json, re, time, zipfile, tkinter as tk
from pathlib import Path
from tkinter import ttk, filedialog

PACK_FORMAT = 75                      # Minecraft 1.21.11
LIMIT = 512 * 1024 * 1024             # Schutz vor Zip-Bomben
LOADERS = {"fabric.mod.json": "Fabric", "META-INF/mods.toml": "Forge",
           "META-INF/neoforge.mods.toml": "NeoForge"}

def analyze(jar):
    with zipfile.ZipFile(jar) as z:
        names = [n for n in z.namelist() if not n.endswith("/")]
        mod_id = Path(jar).stem
        if "fabric.mod.json" in names:
            mod_id = json.loads(z.read("fabric.mod.json"), strict=False).get("id", mod_id)
        else:
            for meta in list(LOADERS)[1:]:
                if meta in names:
                    m = re.search(r'modId\s*=\s*"([^"]+)"', z.read(meta).decode())
                    mod_id = m[1] if m else mod_id
        mod_id = re.sub(r"[^a-z0-9_.-]", "_", mod_id.lower())
        own = f"assets/{mod_id}/modpackloader/extension.json"
        assets = [n for n in names if n.startswith("assets/") and n != own
                  and ".." not in n.split("/") and not n.endswith(".class")]
        if sum(z.getinfo(n).file_size for n in assets) > LIMIT:
            raise ValueError("Ressourcen sind größer als 512 MB")
    classes = sum(n.endswith(".class") for n in names)
    data = sum(n.startswith("data/") for n in names)
    libs = sum(n.endswith(".jar") for n in names)
    missing = [text for count, text in (
        (classes, f"{classes} Java-Klassen (Logik, neue Items/Blöcke/Mobs, Mixins)"),
        (data, f"{data} Datendateien (Rezepte, Loot, Tags): gehören in ein Datapack"),
        (libs, f"{libs} eingebettete Bibliotheken")) if count]
    return {"id": mod_id, "assets": assets, "missing": missing, "own": own,
            "loader": ", ".join(v for k, v in LOADERS.items() if k in names) or "unbekannt"}

def convert(jar, out_dir, priority, progress):
    info = analyze(jar)
    out = Path(out_dir) / f"{info['id']}-resourcepack.zip"
    mcmeta = {"pack": {"description": f"Konvertiert aus {info['id']}",
                       "min_format": PACK_FORMAT, "max_format": PACK_FORMAT}}
    ext = {"format": 1, "id": info["id"], "priority": priority,
           "tooltips": {}, "join_messages": []}
    # Modus "x": vorhandene Packs werden nie überschrieben
    with zipfile.ZipFile(jar) as src, zipfile.ZipFile(out, "x", zipfile.ZIP_DEFLATED) as dst:
        for i, name in enumerate(info["assets"], 1):
            dst.writestr(name, src.read(name))
            progress(i, len(info["assets"]))
        dst.writestr("pack.mcmeta", json.dumps(mcmeta))
        dst.writestr(info["own"], json.dumps(ext, indent=2))
    return out, info

def inspect_pack(path):
    """Liefert (Priorität, Erweiterungs-IDs, Beschreibungszeile)."""
    with zipfile.ZipFile(path) as z:
        pack = json.loads(z.read("pack.mcmeta").decode("utf-8-sig"))["pack"]
        major = lambda v: v[0] if isinstance(v, list) else v
        low = major(pack.get("min_format", pack.get("pack_format", 0)))
        high = major(pack.get("max_format", pack.get("pack_format", 0)))
        exts = [json.loads(z.read(n)) for n in z.namelist()
                if re.fullmatch(r"assets/[^/]+/modpackloader/.+\.json", n)]
        optifine = any(n.startswith("assets/minecraft/optifine/") for n in z.namelist())
    prio = max((e.get("priority", 0) for e in exts), default=0)
    state = "passt zu 1.21.11" if low <= PACK_FORMAT <= high else "andere Version"
    ids = [e.get("id") for e in exts]
    line = f"{path.name}: {state}, Erweiterungen: {', '.join(map(str, ids)) or 'keine'}, Priorität {prio}"
    return prio, ids, line + (", nutzt OptiFine-Funktionen" if optifine else "")

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("ModPack Converter")
        self.geometry("780x520")
        self.configure(bg="#24312a")
        s = ttk.Style(self)
        s.theme_use("clam")
        s.configure(".", background="#24312a", foreground="#eef3ea",
                    fieldbackground="#324238", font=("Segoe UI", 10))
        s.configure("TButton", background="#4f7d3a", padding=8)
        s.configure("TNotebook.Tab", padding=(14, 6))
        s.map("TButton", background=[("active", "#619747")])
        s.map("TNotebook.Tab", background=[("selected", "#4f7d3a")])
        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=10, pady=10)
        conv, packs, guide, log = (ttk.Frame(nb, padding=12) for _ in range(4))
        for frame, title in ((conv, "Mod-Converter"), (packs, "Resourcepacks und Kompatibilität"),
                             (guide, "Anleitung"), (log, "Fehlerprotokoll")):
            nb.add(frame, text=title)
        self.prio = tk.IntVar(value=100)
        ttk.Label(conv, text="Priorität (höhere Zahl gewinnt)").pack(anchor="w")
        ttk.Spinbox(conv, from_=0, to=1000, textvariable=self.prio, width=6).pack(anchor="w")
        ttk.Button(conv, text="Mod auswählen und konvertieren", command=self.run).pack(anchor="w", pady=8)
        self.bar = ttk.Progressbar(conv)
        self.bar.pack(fill="x")
        self.report = self.textbox(conv)
        ttk.Button(packs, text="Resourcepack-Ordner prüfen", command=self.scan).pack(anchor="w")
        self.packs = self.textbox(packs)
        readme = Path(__file__).with_name("README.md")
        self.textbox(guide).insert("end", readme.read_text(encoding="utf-8"))
        self.log = self.textbox(log)

    def textbox(self, parent):
        box = tk.Text(parent, bg="#1b241f", fg="#eef3ea", relief="flat", wrap="word", padx=8, pady=8)
        box.pack(fill="both", expand=True, pady=6)
        return box

    def show(self, box, text):
        box.delete("1.0", "end")
        box.insert("end", text)

    def fail(self, what, error):
        self.log.insert("end", f"{time.strftime('%H:%M:%S')} {what}: {error}\n")

    def progress(self, i, total):
        self.bar.config(maximum=total, value=i)
        self.update_idletasks()

    def run(self):
        jar = filedialog.askopenfilename(filetypes=[("Minecraft-Mod", "*.jar")])
        out = jar and filedialog.askdirectory(title="Speicherort für das Resourcepack")
        if not out:
            return
        try:
            path, info = convert(jar, out, self.prio.get(), self.progress)
            self.show(self.report, f"Fertig: {path}\nLoader: {info['loader']}\n"
                      f"Übernommene Dateien: {len(info['assets'])}\n\nNicht unterstützt:\n"
                      + "\n".join(info["missing"] or ["nichts gefunden"]))
        except Exception as e:
            self.show(self.report, "Fehlgeschlagen. Details im Fehlerprotokoll.")
            self.fail(jar, e)

    def scan(self):
        folder = filedialog.askdirectory()
        if not folder:
            return
        rows, seen = [], set()
        for f in Path(folder).glob("*.zip"):
            try:
                rows.append(inspect_pack(f))
            except Exception as e:
                self.fail(f.name, e)
        lines = []
        for _, ids, line in sorted(rows, key=lambda r: r[0], reverse=True):
            double = seen.intersection(ids)
            seen.update(ids)
            lines.append(line + (" (doppelte ID, wird vom höheren Pack verdrängt)" if double else ""))
        self.show(self.packs, "\n\n".join(lines) or "Keine lesbaren Resourcepacks gefunden.")

if __name__ == "__main__":
    App().mainloop()
