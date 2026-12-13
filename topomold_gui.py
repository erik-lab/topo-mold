#!/usr/bin/env python3
"""topomold_gui.py - a small window for topomold.py.

Run:  python topomold_gui.py

Pick a place and how many miles across, or a bounding box, or your own GeoTIFF.
Preview shows a shaded map of the area and how deep the cast will be;
Make STL files writes the positive, the mold and a preview PNG to the output folder.
"""
import base64, os, queue, subprocess, sys, threading, traceback
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

import topomold as tm

HERE = os.path.dirname(os.path.abspath(__file__))


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Topo Mold")
        self.minsize(860, 660)
        self.q = queue.Queue()
        self.busy = False
        self.preview_img = None
        d = tm.Settings()

        self.v = dict(
            where=tk.StringVar(value="place"),
            place=tk.StringVar(value="Anchorage, Alaska"), miles=tk.StringVar(value="30"),
            west=tk.StringVar(), south=tk.StringVar(), east=tk.StringVar(), north=tk.StringVar(),
            dem=tk.StringVar(), name=tk.StringVar(),
            size_mm=tk.StringVar(value=f"{d.size_mm:g}"),
            max_depth_mm=tk.StringVar(value=f"{d.max_depth_mm:g}"),
            fit_depth=tk.BooleanVar(value=d.fit_depth),
            base_mm=tk.StringVar(value=f"{d.base_mm:g}"),
            land_exag=tk.StringVar(value=f"{d.land_exag:g}"),
            sea_exag=tk.StringVar(value=f"{d.sea_exag:g}"),
            res_mm=tk.StringVar(value=f"{d.res_mm:g}"),
            wall_mm=tk.StringVar(value=f"{d.wall_mm:g}"),
            floor_mm=tk.StringVar(value=f"{d.floor_mm:g}"),
            mode=tk.StringVar(value=d.mode),
            outdir=tk.StringVar(value=os.path.join(HERE, "output")),
        )
        self._build()
        self._where_changed()
        self.after(100, self._poll)

    # ------------------------------------------------------------ layout
    def _build(self):
        v = self.v
        left = ttk.Frame(self, padding=10)
        left.grid(row=0, column=0, sticky="ns")
        right = ttk.Frame(self, padding=(0, 10, 10, 10))
        right.grid(row=0, column=1, sticky="nsew")
        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)

        # where
        wf = ttk.LabelFrame(left, text="Where", padding=8)
        wf.grid(row=0, column=0, sticky="ew")
        self.where_rows = {}
        ttk.Radiobutton(wf, text="Place", value="place", variable=v["where"],
                        command=self._where_changed).grid(row=0, column=0, sticky="w")
        e_place = ttk.Entry(wf, textvariable=v["place"], width=28)
        e_place.grid(row=0, column=1, columnspan=3, sticky="ew", pady=2)
        ttk.Label(wf, text="Miles across").grid(row=1, column=1, sticky="e")
        e_miles = ttk.Entry(wf, textvariable=v["miles"], width=7)
        e_miles.grid(row=1, column=2, sticky="w", pady=2)
        self.where_rows["place"] = [e_place, e_miles]

        ttk.Radiobutton(wf, text="Box", value="bbox", variable=v["where"],
                        command=self._where_changed).grid(row=2, column=0, sticky="w", pady=(6, 0))
        box = []
        for i, (key, lab) in enumerate([("west", "W"), ("south", "S"), ("east", "E"), ("north", "N")]):
            f = ttk.Frame(wf)
            f.grid(row=3 + i // 2, column=1 + (i % 2) * 2, columnspan=2, sticky="w")
            ttk.Label(f, text=lab, width=2).pack(side="left")
            e = ttk.Entry(f, textvariable=v[key], width=10)
            e.pack(side="left", pady=1)
            box.append(e)
        self.where_rows["bbox"] = box

        ttk.Radiobutton(wf, text="GeoTIFF", value="dem", variable=v["where"],
                        command=self._where_changed).grid(row=5, column=0, sticky="w", pady=(6, 0))
        e_dem = ttk.Entry(wf, textvariable=v["dem"], width=20)
        e_dem.grid(row=5, column=1, columnspan=2, sticky="ew", pady=(6, 0))
        b_dem = ttk.Button(wf, text="Browse", width=7, command=self._pick_dem)
        b_dem.grid(row=5, column=3, sticky="w", pady=(6, 0))
        self.where_rows["dem"] = [e_dem, b_dem]

        # piece
        pf = ttk.LabelFrame(left, text="Piece", padding=8)
        pf.grid(row=1, column=0, sticky="ew", pady=8)
        r = 0
        for key, lab in [("size_mm", "Size (mm, longest side)"), ("max_depth_mm", "Max cast depth (mm)"),
                         ("base_mm", "Base under lowest point (mm)"),
                         ("land_exag", "Land emphasis"), ("sea_exag", "Sea-floor emphasis")]:
            ttk.Label(pf, text=lab).grid(row=r, column=0, sticky="w")
            ttk.Entry(pf, textvariable=v[key], width=8).grid(row=r, column=1, sticky="w", pady=1)
            r += 1
        ttk.Checkbutton(pf, text="Fit relief to max depth", variable=v["fit_depth"]).grid(
            row=r, column=0, columnspan=2, sticky="w", pady=(4, 0))

        # output
        of = ttk.LabelFrame(left, text="Output", padding=8)
        of.grid(row=2, column=0, sticky="ew")
        ttk.Label(of, text="Make").grid(row=0, column=0, sticky="w")
        ttk.Combobox(of, textvariable=v["mode"], values=["both", "positive", "mold"], width=9,
                     state="readonly").grid(row=0, column=1, sticky="w", pady=1)
        for i, (key, lab) in enumerate([("wall_mm", "Mold wall (mm)"), ("floor_mm", "Mold floor (mm)"),
                                        ("res_mm", "Mesh spacing (mm)")], start=1):
            ttk.Label(of, text=lab).grid(row=i, column=0, sticky="w")
            ttk.Entry(of, textvariable=v[key], width=8).grid(row=i, column=1, sticky="w", pady=1)
        ttk.Label(of, text="File name").grid(row=4, column=0, sticky="w")
        ttk.Entry(of, textvariable=v["name"], width=14).grid(row=4, column=1, sticky="w", pady=1)
        ttk.Label(of, text="(blank = from place)", foreground="gray").grid(row=5, column=1, sticky="w")
        ttk.Label(of, text="Folder").grid(row=6, column=0, sticky="w")
        ff = ttk.Frame(of)
        ff.grid(row=6, column=1, sticky="w")
        ttk.Entry(ff, textvariable=v["outdir"], width=14).pack(side="left")
        ttk.Button(ff, text="...", width=3, command=self._pick_out).pack(side="left")

        # buttons
        bf = ttk.Frame(left)
        bf.grid(row=3, column=0, sticky="ew", pady=(10, 0))
        self.b_prev = ttk.Button(bf, text="Preview", command=self.preview)
        self.b_make = ttk.Button(bf, text="Make STL files", command=self.make)
        self.b_open = ttk.Button(bf, text="Open folder", command=self.open_folder)
        for b in (self.b_prev, self.b_make, self.b_open):
            b.pack(side="left", expand=True, fill="x", padx=2)

        # preview + log
        self.pic = ttk.Label(right, text="Preview appears here", anchor="center",
                             relief="groove", padding=4)
        self.pic.grid(row=0, column=0, sticky="nsew")
        self.log_box = tk.Text(right, height=10, wrap="word", state="disabled")
        self.log_box.grid(row=1, column=0, sticky="nsew", pady=(8, 0))
        right.columnconfigure(0, weight=1)
        right.rowconfigure(0, weight=3)
        right.rowconfigure(1, weight=1)

    def _where_changed(self):
        for key, widgets in self.where_rows.items():
            for w in widgets:
                w.configure(state="normal" if key == self.v["where"].get() else "disabled")

    def _pick_dem(self):
        p = filedialog.askopenfilename(filetypes=[("GeoTIFF", "*.tif *.tiff"), ("All files", "*.*")])
        if p:
            self.v["dem"].set(p)

    def _pick_out(self):
        p = filedialog.askdirectory(initialdir=self.v["outdir"].get() or HERE)
        if p:
            self.v["outdir"].set(p)

    # ------------------------------------------------------------ reading the form
    def _num(self, key, label):
        try:
            return float(self.v[key].get())
        except ValueError:
            raise ValueError(f"{label} must be a number") from None

    def _form(self):
        v = self.v
        s = tm.Settings(
            size_mm=self._num("size_mm", "Size"), max_depth_mm=self._num("max_depth_mm", "Max cast depth"),
            fit_depth=v["fit_depth"].get(), base_mm=self._num("base_mm", "Base"),
            land_exag=self._num("land_exag", "Land emphasis"), sea_exag=self._num("sea_exag", "Sea-floor emphasis"),
            res_mm=self._num("res_mm", "Mesh spacing"), wall_mm=self._num("wall_mm", "Mold wall"),
            floor_mm=self._num("floor_mm", "Mold floor"), mode=v["mode"].get())
        s.check()
        where = v["where"].get()
        area = dict(place=None, miles=None, bbox=None, dem=None)
        if where == "place":
            if not v["place"].get().strip():
                raise ValueError("type a place name")
            area.update(place=v["place"].get().strip(), miles=self._num("miles", "Miles across"))
        elif where == "bbox":
            area["bbox"] = [self._num(k, k.title()) for k in ("west", "south", "east", "north")]
        else:
            if not os.path.isfile(v["dem"].get()):
                raise ValueError("choose a GeoTIFF file")
            area["dem"] = v["dem"].get()
        return s, area

    # ------------------------------------------------------------ actions
    def preview(self):
        self._start(self._do_preview)

    def make(self):
        self._start(self._do_make)

    def open_folder(self):
        d = self.v["outdir"].get()
        os.makedirs(d, exist_ok=True)
        if sys.platform.startswith("win"):
            os.startfile(d)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", d])
        else:
            subprocess.Popen(["xdg-open", d])

    def _do_preview(self, s, area, log):
        b, dem, _ = tm.resolve_area(**area, log=log)
        z, b = tm.get_elevation(b, dem, os.path.join(HERE, "dem_cache"), log)
        tm.build_heights(z, b, s, log)
        self.q.put(("image", tm.png_bytes(tm.preview_rgb(z, b))))

    def _do_make(self, s, area, log):
        paths, _ = tm.run(**area, name=self.v["name"].get().strip() or None, settings=s,
                          outdir=self.v["outdir"].get(), cache_dir=os.path.join(HERE, "dem_cache"), log=log)
        png = [p for p in paths if p.endswith(".png")]
        if png:
            with open(png[0], "rb") as f:
                self.q.put(("image", f.read()))
        log("Done.")

    def _start(self, job):
        if self.busy:
            return
        try:
            s, area = self._form()
        except ValueError as ex:
            messagebox.showerror("Topo Mold", str(ex))
            return
        self.busy = True
        for b in (self.b_prev, self.b_make):
            b.configure(state="disabled")
        self.config(cursor="watch")
        log = lambda msg: self.q.put(("log", msg))

        def work():
            try:
                job(s, area, log)
            except Exception as ex:          # show any failure in the log and a dialog
                self.q.put(("error", f"{type(ex).__name__}: {ex}", traceback.format_exc()))
            finally:
                self.q.put(("done",))
        threading.Thread(target=work, daemon=True).start()

    def _poll(self):
        try:
            while True:
                msg = self.q.get_nowait()
                if msg[0] == "log":
                    self._log(msg[1])
                elif msg[0] == "image":
                    self.preview_img = tk.PhotoImage(data=base64.b64encode(msg[1]).decode("ascii"))
                    self.pic.configure(image=self.preview_img, text="")
                elif msg[0] == "error":
                    self._log("Error: " + msg[1])
                    messagebox.showerror("Topo Mold", msg[1])
                elif msg[0] == "done":
                    self.busy = False
                    for b in (self.b_prev, self.b_make):
                        b.configure(state="normal")
                    self.config(cursor="")
        except queue.Empty:
            pass
        self.after(100, self._poll)

    def _log(self, text):
        self.log_box.configure(state="normal")
        self.log_box.insert("end", text + "\n")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")


if __name__ == "__main__":
    App().mainloop()
