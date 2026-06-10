"""
DeniableVault — UI
Two keys. One vault. Zero evidence.
"""
import os
import threading
from pathlib import Path
from tkinter import filedialog
from typing import Optional

import customtkinter as ctk

from core.vault import (
    create_vault, open_vault, extract_files,
    OpenResult, VAULT_SIZES, max_bytes_for_size,
)

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

C = {
    "bg":       "#0a0a0f",
    "panel":    "#12121c",
    "surface":  "#1b1b28",
    "border":   "#2d2d45",
    "outer":    "#06b6d4",   # teal  — outer / decoy compartment
    "hidden":   "#8b5cf6",   # violet — hidden / real compartment
    "text":     "#e2e8f0",
    "muted":    "#64748b",
    "success":  "#22c55e",
    "error":    "#ef4444",
    "warn":     "#f59e0b",
    "btn_fg":   "#0a0a0f",
}


def _human(n: int) -> str:
    if n < 1024:        return f"{n} B"
    if n < 1024 ** 2:   return f"{n / 1024:.1f} KB"
    if n < 1024 ** 3:   return f"{n / 1024**2:.1f} MB"
    return f"{n / 1024**3:.2f} GB"


class _PasswordEntry(ctk.CTkFrame):
    """Password field with visibility toggle."""

    def __init__(self, parent, placeholder="Password…", **kwargs):
        super().__init__(parent, fg_color="transparent", **kwargs)
        self._visible = False

        self._entry = ctk.CTkEntry(
            self, placeholder_text=placeholder,
            show="●", height=36,
            fg_color=C["surface"], border_color=C["border"],
            text_color=C["text"], placeholder_text_color=C["muted"],
        )
        self._entry.pack(side="left", fill="x", expand=True)

        self._btn = ctk.CTkButton(
            self, text="👁", width=36, height=36,
            fg_color=C["surface"], hover_color=C["border"],
            text_color=C["muted"], border_width=1, border_color=C["border"],
            command=self._toggle,
        )
        self._btn.pack(side="left", padx=(4, 0))

    def _toggle(self):
        self._visible = not self._visible
        self._entry.configure(show="" if self._visible else "●")
        self._btn.configure(text="🙈" if self._visible else "👁")

    def get(self) -> str:
        return self._entry.get()

    def clear(self):
        self._entry.delete(0, "end")


class _FileRow(ctk.CTkFrame):
    """Single file entry inside a compartment list."""

    def __init__(self, parent, filename: str, filesize: int, on_remove, **kwargs):
        super().__init__(parent, fg_color=C["surface"],
                         corner_radius=6, **kwargs)
        self.columnconfigure(0, weight=1)

        ctk.CTkLabel(
            self, text=filename, anchor="w",
            font=("Segoe UI", 11), text_color=C["text"],
        ).grid(row=0, column=0, sticky="ew", padx=(10, 4), pady=6)

        ctk.CTkLabel(
            self, text=_human(filesize), anchor="e",
            font=("Segoe UI", 10), text_color=C["muted"],
        ).grid(row=0, column=1, padx=(0, 6), pady=6)

        ctk.CTkButton(
            self, text="✕", width=28, height=28,
            fg_color="transparent", hover_color=C["error"],
            text_color=C["muted"], font=("Segoe UI", 11),
            command=on_remove,
        ).grid(row=0, column=2, padx=(0, 6), pady=4)


class _CompartmentPanel(ctk.CTkFrame):
    """
    Panel for one compartment (outer or hidden).
    Manages its own file list and password field.
    """

    def __init__(self, parent, label: str, color: str,
                 description: str, on_size_change, **kwargs):
        super().__init__(parent, fg_color=C["panel"],
                         corner_radius=10, border_width=1,
                         border_color=color, **kwargs)
        self._color          = color
        self._on_size_change = on_size_change
        self._files: dict[str, int] = {}   # path → size

        self._build(label, color, description)

    def _build(self, label, color, description):
        # ── Title ─────────────────────────────────────────────────────
        hdr = ctk.CTkFrame(self, fg_color="transparent")
        hdr.pack(fill="x", padx=14, pady=(12, 0))

        ctk.CTkLabel(
            hdr, text="⬤", font=("Segoe UI", 10),
            text_color=color,
        ).pack(side="left", padx=(0, 6))

        ctk.CTkLabel(
            hdr, text=label.upper(),
            font=("Segoe UI", 12, "bold"), text_color=C["text"],
        ).pack(side="left")

        self._size_lbl = ctk.CTkLabel(
            hdr, text="0 B", font=("Segoe UI", 10),
            text_color=C["muted"],
        )
        self._size_lbl.pack(side="right")

        ctk.CTkLabel(
            self, text=description, font=("Segoe UI", 10),
            text_color=C["muted"], wraplength=340, justify="left",
        ).pack(fill="x", padx=14, pady=(4, 8))

        ctk.CTkFrame(self, height=1, fg_color=C["border"]).pack(
            fill="x", padx=14, pady=(0, 8))

        # ── File list ─────────────────────────────────────────────────
        self._list_frame = ctk.CTkScrollableFrame(
            self, fg_color="transparent", height=200,
            scrollbar_button_color=C["border"],
        )
        self._list_frame.pack(fill="both", expand=True, padx=10, pady=(0, 6))
        self._list_frame.columnconfigure(0, weight=1)

        self._empty_lbl = ctk.CTkLabel(
            self._list_frame, text="No files added yet.",
            font=("Segoe UI", 10), text_color=C["muted"],
        )
        self._empty_lbl.grid(row=0, column=0, pady=20)

        # ── Buttons ───────────────────────────────────────────────────
        btn_row = ctk.CTkFrame(self, fg_color="transparent")
        btn_row.pack(fill="x", padx=10, pady=(0, 8))

        ctk.CTkButton(
            btn_row, text="+ Add Files", height=32,
            fg_color=color, hover_color=self._darker(color),
            text_color=C["btn_fg"], font=("Segoe UI", 11, "bold"),
            command=self._add_files,
        ).pack(side="left", padx=(0, 6))

        ctk.CTkButton(
            btn_row, text="Clear all", height=32,
            fg_color=C["surface"], hover_color=C["border"],
            text_color=C["muted"], font=("Segoe UI", 11),
            command=self._clear,
        ).pack(side="left")

        # ── Password ──────────────────────────────────────────────────
        ctk.CTkLabel(
            self, text="Compartment password",
            font=("Segoe UI", 10), text_color=C["muted"], anchor="w",
        ).pack(fill="x", padx=14, pady=(6, 2))

        self.password = _PasswordEntry(self)
        self.password.pack(fill="x", padx=10, pady=(0, 12))

    # ── File management ───────────────────────────────────────────────

    def _add_files(self):
        paths = filedialog.askopenfilenames(title="Add files to compartment")
        if not paths:
            return
        for p in paths:
            if p not in self._files:
                self._files[p] = os.path.getsize(p)
        self._refresh_list()
        self._on_size_change()

    def _remove(self, path: str):
        self._files.pop(path, None)
        self._refresh_list()
        self._on_size_change()

    def _clear(self):
        self._files.clear()
        self._refresh_list()
        self._on_size_change()

    def _refresh_list(self):
        for w in self._list_frame.winfo_children():
            w.destroy()

        if not self._files:
            self._empty_lbl = ctk.CTkLabel(
                self._list_frame, text="No files added yet.",
                font=("Segoe UI", 10), text_color=C["muted"],
            )
            self._empty_lbl.grid(row=0, column=0, pady=20)
            self._size_lbl.configure(text="0 B")
            return

        for i, (path, size) in enumerate(self._files.items()):
            row = _FileRow(
                self._list_frame,
                filename=Path(path).name,
                filesize=size,
                on_remove=lambda p=path: self._remove(p),
            )
            row.grid(row=i, column=0, sticky="ew", pady=2)
            self._list_frame.columnconfigure(0, weight=1)

        total = sum(self._files.values())
        self._size_lbl.configure(text=_human(total))

    @property
    def file_paths(self) -> list[str]:
        return list(self._files.keys())

    @property
    def total_bytes(self) -> int:
        return sum(self._files.values())

    @staticmethod
    def _darker(hex_color: str) -> str:
        r = int(hex_color[1:3], 16)
        g = int(hex_color[3:5], 16)
        b = int(hex_color[5:7], 16)
        r = max(0, r - 30)
        g = max(0, g - 30)
        b = max(0, b - 30)
        return f"#{r:02x}{g:02x}{b:02x}"


class DeniableVaultApp(ctk.CTk):

    def __init__(self):
        super().__init__()
        self.title("DeniableVault")
        self.geometry("980x720")
        self.minsize(820, 600)
        self.configure(fg_color=C["bg"])

        self._open_result: Optional[OpenResult] = None
        self._vault_size_var = ctk.StringVar(value="10 MB")

        self._build_header()
        self._build_tabs()

    # ── Header ────────────────────────────────────────────────────────────

    def _build_header(self):
        hdr = ctk.CTkFrame(self, height=52, fg_color=C["panel"],
                           corner_radius=0)
        hdr.pack(fill="x")
        hdr.pack_propagate(False)

        ctk.CTkLabel(
            hdr, text="🔐  DeniableVault",
            font=("Segoe UI", 17, "bold"), text_color=C["text"],
        ).pack(side="left", padx=20)

        ctk.CTkLabel(
            hdr, text="by AML-COL · github.com/AML-COL/DeniableVault",
            font=("Segoe UI", 10), text_color=C["muted"],
        ).pack(side="right", padx=20)

    # ── Tabs ──────────────────────────────────────────────────────────────

    def _build_tabs(self):
        self._tabs = ctk.CTkTabview(
            self, fg_color=C["panel"],
            segmented_button_fg_color=C["bg"],
            segmented_button_selected_color=C["surface"],
            segmented_button_selected_hover_color=C["border"],
            segmented_button_unselected_color=C["bg"],
            segmented_button_unselected_hover_color=C["surface"],
            text_color=C["text"],
            border_width=0,
        )
        self._tabs.pack(fill="both", expand=True, padx=12, pady=10)

        self._tabs.add("  Create  ")
        self._tabs.add("  Open  ")
        self._tabs.add("  About  ")

        self._build_create_tab(self._tabs.tab("  Create  "))
        self._build_open_tab(self._tabs.tab("  Open  "))
        self._build_about_tab(self._tabs.tab("  About  "))

    # ──────────────────────────────────────────────────────────────────────
    # CREATE TAB
    # ──────────────────────────────────────────────────────────────────────

    def _build_create_tab(self, tab):
        tab.configure(fg_color=C["bg"])

        # ── Two compartment panels side by side ───────────────────────
        panels = ctk.CTkFrame(tab, fg_color="transparent")
        panels.pack(fill="both", expand=True, pady=(6, 8))
        panels.columnconfigure(0, weight=1)
        panels.columnconfigure(1, weight=1)

        self._outer_panel = _CompartmentPanel(
            panels,
            label="Outer Compartment",
            color=C["outer"],
            description=(
                "Decoy files shown when this vault is opened under duress. "
                "Keep real-looking but non-sensitive content here."
            ),
            on_size_change=self._update_capacity_label,
        )
        self._outer_panel.grid(row=0, column=0, sticky="nsew", padx=(0, 5))

        self._hidden_panel = _CompartmentPanel(
            panels,
            label="Hidden Compartment",
            color=C["hidden"],
            description=(
                "Your actual sensitive files. "
                "Cryptographically indistinguishable from the outer section — "
                "its existence cannot be proved without the password."
            ),
            on_size_change=self._update_capacity_label,
        )
        self._hidden_panel.grid(row=0, column=1, sticky="nsew", padx=(5, 0))

        # ── Vault settings ────────────────────────────────────────────
        settings = ctk.CTkFrame(tab, fg_color=C["panel"],
                                corner_radius=10, border_width=1,
                                border_color=C["border"])
        settings.pack(fill="x", pady=(0, 4))

        settings.columnconfigure(1, weight=1)

        # Row 0: output path
        ctk.CTkLabel(
            settings, text="Vault file",
            font=("Segoe UI", 11), text_color=C["muted"],
        ).grid(row=0, column=0, padx=(14, 8), pady=(12, 4), sticky="w")

        self._create_path_var = ctk.StringVar()
        path_entry = ctk.CTkEntry(
            settings, textvariable=self._create_path_var,
            placeholder_text="Choose where to save the vault…",
            fg_color=C["surface"], border_color=C["border"],
            text_color=C["text"], placeholder_text_color=C["muted"],
            height=34,
        )
        path_entry.grid(row=0, column=1, sticky="ew", padx=(0, 6), pady=(12, 4))

        ctk.CTkButton(
            settings, text="Browse", width=80, height=34,
            fg_color=C["surface"], hover_color=C["border"],
            text_color=C["text"], border_width=1, border_color=C["border"],
            command=self._browse_save,
        ).grid(row=0, column=2, padx=(0, 14), pady=(12, 4))

        # Row 1: vault size
        ctk.CTkLabel(
            settings, text="Vault size",
            font=("Segoe UI", 11), text_color=C["muted"],
        ).grid(row=1, column=0, padx=(14, 8), pady=4, sticky="w")

        size_row = ctk.CTkFrame(settings, fg_color="transparent")
        size_row.grid(row=1, column=1, columnspan=2, sticky="w", pady=4, padx=(0, 14))

        ctk.CTkOptionMenu(
            size_row,
            values=list(VAULT_SIZES.keys()),
            variable=self._vault_size_var,
            fg_color=C["surface"], button_color=C["border"],
            button_hover_color=C["border"], dropdown_fg_color=C["surface"],
            text_color=C["text"], dropdown_text_color=C["text"],
            width=120, height=34,
            command=lambda _: self._update_capacity_label(),
        ).pack(side="left")

        self._capacity_lbl = ctk.CTkLabel(
            size_row, text="",
            font=("Segoe UI", 10), text_color=C["muted"],
        )
        self._capacity_lbl.pack(side="left", padx=(12, 0))
        self._update_capacity_label()

        # Row 2: create button + progress
        action_row = ctk.CTkFrame(settings, fg_color="transparent")
        action_row.grid(row=2, column=0, columnspan=3,
                        sticky="ew", padx=14, pady=(8, 12))
        action_row.columnconfigure(1, weight=1)

        self._create_btn = ctk.CTkButton(
            action_row, text="CREATE VAULT", height=38,
            fg_color=C["hidden"], hover_color="#7c3aed",
            text_color="white", font=("Segoe UI", 12, "bold"),
            command=self._start_create,
        )
        self._create_btn.grid(row=0, column=0, padx=(0, 14))

        self._create_progress = ctk.CTkProgressBar(
            action_row, fg_color=C["surface"],
            progress_color=C["hidden"], height=10,
        )
        self._create_progress.grid(row=0, column=1, sticky="ew")
        self._create_progress.set(0)

        self._create_status = ctk.CTkLabel(
            action_row, text="", font=("Segoe UI", 10),
            text_color=C["muted"], anchor="w",
        )
        self._create_status.grid(row=1, column=0, columnspan=2,
                                  sticky="w", pady=(4, 0))

    def _browse_save(self):
        path = filedialog.asksaveasfilename(
            title="Save vault as…",
            defaultextension=".vault",
            filetypes=[("DeniableVault", "*.vault"), ("All files", "*")],
        )
        if path:
            self._create_path_var.set(path)

    def _update_capacity_label(self):
        size_name = self._vault_size_var.get()
        vault_size = VAULT_SIZES[size_name]
        cap = max_bytes_for_size(vault_size)

        outer_used  = self._outer_panel.total_bytes
        hidden_used = self._hidden_panel.total_bytes

        pct_o = min(100, outer_used  * 100 // cap) if cap else 0
        pct_h = min(100, hidden_used * 100 // cap) if cap else 0

        self._capacity_lbl.configure(
            text=(
                f"Capacity per compartment: {_human(cap)}   "
                f"│  Outer: {_human(outer_used)} ({pct_o}%)   "
                f"│  Hidden: {_human(hidden_used)} ({pct_h}%)"
            )
        )

    # ── Create worker ─────────────────────────────────────────────────

    def _start_create(self):
        path    = self._create_path_var.get().strip()
        pw_out  = self._outer_panel.password.get()
        pw_hid  = self._hidden_panel.password.get()
        size_nm = self._vault_size_var.get()

        if not path:
            self._set_create_status("Choose a destination file first.", C["warn"])
            return
        if not pw_out:
            self._set_create_status("Enter a password for the outer compartment.", C["warn"])
            return
        if not pw_hid:
            self._set_create_status("Enter a password for the hidden compartment.", C["warn"])
            return
        if pw_out == pw_hid:
            self._set_create_status(
                "Both passwords are identical — the hidden compartment would be inaccessible.", C["warn"])
            return

        vault_size = VAULT_SIZES[size_nm]
        outer_files  = self._outer_panel.file_paths
        hidden_files = self._hidden_panel.file_paths

        self._create_btn.configure(state="disabled")
        self._create_progress.set(0)

        def _run():
            try:
                create_vault(
                    path=path,
                    vault_size=vault_size,
                    outer_files=outer_files,
                    hidden_files=hidden_files,
                    pw_outer=pw_out,
                    pw_hidden=pw_hid,
                    progress_cb=lambda pct, msg: self.after(
                        0, lambda: self._on_create_progress(pct, msg)),
                )
                self.after(0, lambda: self._on_create_done(path))
            except Exception as exc:
                self.after(0, lambda: self._on_create_error(str(exc)))

        threading.Thread(target=_run, daemon=True).start()

    def _on_create_progress(self, pct: float, msg: str):
        self._create_progress.set(pct)
        self._create_status.configure(text=msg, text_color=C["muted"])

    def _on_create_done(self, path: str):
        self._create_progress.set(1.0)
        fname = Path(path).name
        self._set_create_status(f"✓  {fname} created successfully.", C["success"])
        self._create_btn.configure(state="normal")

    def _on_create_error(self, msg: str):
        self._set_create_status(f"✕  {msg}", C["error"])
        self._create_progress.set(0)
        self._create_btn.configure(state="normal")

    def _set_create_status(self, text: str, color: str):
        self._create_status.configure(text=text, text_color=color)

    # ──────────────────────────────────────────────────────────────────────
    # OPEN TAB
    # ──────────────────────────────────────────────────────────────────────

    def _build_open_tab(self, tab):
        tab.configure(fg_color=C["bg"])

        # ── Input card ────────────────────────────────────────────────
        card = ctk.CTkFrame(tab, fg_color=C["panel"],
                            corner_radius=10, border_width=1,
                            border_color=C["border"])
        card.pack(fill="x", pady=(6, 0))
        card.columnconfigure(1, weight=1)

        ctk.CTkLabel(
            card, text="Vault file",
            font=("Segoe UI", 11), text_color=C["muted"],
        ).grid(row=0, column=0, padx=(14, 8), pady=(14, 6), sticky="w")

        self._open_path_var = ctk.StringVar()
        ctk.CTkEntry(
            card, textvariable=self._open_path_var,
            placeholder_text="Select a .vault file…",
            fg_color=C["surface"], border_color=C["border"],
            text_color=C["text"], placeholder_text_color=C["muted"],
            height=34,
        ).grid(row=0, column=1, sticky="ew", padx=(0, 6), pady=(14, 6))

        ctk.CTkButton(
            card, text="Browse", width=80, height=34,
            fg_color=C["surface"], hover_color=C["border"],
            text_color=C["text"], border_width=1, border_color=C["border"],
            command=self._browse_open,
        ).grid(row=0, column=2, padx=(0, 14), pady=(14, 6))

        ctk.CTkLabel(
            card, text="Password",
            font=("Segoe UI", 11), text_color=C["muted"],
        ).grid(row=1, column=0, padx=(14, 8), pady=(0, 6), sticky="w")

        self._open_password = _PasswordEntry(card, placeholder="Enter password…")
        self._open_password.grid(row=1, column=1, columnspan=2,
                                  sticky="ew", padx=(0, 14), pady=(0, 6))

        # Bind Enter key
        self._open_password._entry.bind("<Return>", lambda _: self._start_open())

        action_row = ctk.CTkFrame(card, fg_color="transparent")
        action_row.grid(row=2, column=0, columnspan=3,
                        sticky="ew", padx=14, pady=(4, 14))
        action_row.columnconfigure(1, weight=1)

        self._open_btn = ctk.CTkButton(
            action_row, text="UNLOCK", height=38,
            fg_color=C["outer"], hover_color="#0891b2",
            text_color="white", font=("Segoe UI", 12, "bold"),
            command=self._start_open,
        )
        self._open_btn.grid(row=0, column=0, padx=(0, 14))

        self._open_spinner = ctk.CTkProgressBar(
            action_row, fg_color=C["surface"],
            progress_color=C["outer"], height=10, mode="indeterminate",
        )
        self._open_spinner.grid(row=0, column=1, sticky="ew")

        self._open_status = ctk.CTkLabel(
            action_row, text="", font=("Segoe UI", 10),
            text_color=C["muted"], anchor="w",
        )
        self._open_status.grid(row=1, column=0, columnspan=2,
                                sticky="w", pady=(4, 0))

        # ── Result card (hidden until unlock succeeds) ─────────────────
        self._result_card = ctk.CTkFrame(tab, fg_color=C["panel"],
                                          corner_radius=10, border_width=1,
                                          border_color=C["border"])

        self._result_header = ctk.CTkFrame(self._result_card, fg_color="transparent")
        self._result_header.pack(fill="x", padx=14, pady=(12, 6))

        self._result_badge = ctk.CTkLabel(
            self._result_header, text="",
            font=("Segoe UI", 12, "bold"),
        )
        self._result_badge.pack(side="left")

        self._result_count = ctk.CTkLabel(
            self._result_header, text="",
            font=("Segoe UI", 10), text_color=C["muted"],
        )
        self._result_count.pack(side="left", padx=(10, 0))

        ctk.CTkFrame(self._result_card, height=1, fg_color=C["border"]).pack(
            fill="x", padx=14, pady=(0, 6))

        self._file_list_frame = ctk.CTkScrollableFrame(
            self._result_card, fg_color="transparent", height=160,
            scrollbar_button_color=C["border"],
        )
        self._file_list_frame.pack(fill="x", padx=10, pady=(0, 8))
        self._file_list_frame.columnconfigure(0, weight=1)

        extract_row = ctk.CTkFrame(self._result_card, fg_color="transparent")
        extract_row.pack(fill="x", padx=14, pady=(0, 12))
        extract_row.columnconfigure(1, weight=1)

        ctk.CTkLabel(
            extract_row, text="Extract to",
            font=("Segoe UI", 11), text_color=C["muted"],
        ).grid(row=0, column=0, padx=(0, 8), sticky="w")

        self._extract_path_var = ctk.StringVar()
        ctk.CTkEntry(
            extract_row, textvariable=self._extract_path_var,
            placeholder_text="Choose output folder…",
            fg_color=C["surface"], border_color=C["border"],
            text_color=C["text"], placeholder_text_color=C["muted"],
            height=32,
        ).grid(row=0, column=1, sticky="ew", padx=(0, 6))

        ctk.CTkButton(
            extract_row, text="Browse", width=72, height=32,
            fg_color=C["surface"], hover_color=C["border"],
            text_color=C["text"], border_width=1, border_color=C["border"],
            command=self._browse_extract,
        ).grid(row=0, column=2, padx=(0, 0))

        self._extract_btn = ctk.CTkButton(
            self._result_card, text="EXTRACT ALL FILES", height=36,
            fg_color=C["success"], hover_color="#16a34a",
            text_color="white", font=("Segoe UI", 11, "bold"),
            command=self._start_extract,
        )
        self._extract_btn.pack(padx=14, pady=(0, 4), anchor="w")

        self._extract_status = ctk.CTkLabel(
            self._result_card, text="",
            font=("Segoe UI", 10), text_color=C["muted"], anchor="w",
        )
        self._extract_status.pack(fill="x", padx=14, pady=(0, 10))

    def _browse_open(self):
        path = filedialog.askopenfilename(
            title="Open vault",
            filetypes=[("DeniableVault", "*.vault"), ("All files", "*")],
        )
        if path:
            self._open_path_var.set(path)

    def _browse_extract(self):
        path = filedialog.askdirectory(title="Extract files to…")
        if path:
            self._extract_path_var.set(path)

    # ── Open worker ───────────────────────────────────────────────────

    def _start_open(self):
        path = self._open_path_var.get().strip()
        pw   = self._open_password.get()

        if not path:
            self._open_status.configure(text="Select a vault file first.", text_color=C["warn"])
            return
        if not pw:
            self._open_status.configure(text="Enter a password.", text_color=C["warn"])
            return

        self._open_btn.configure(state="disabled")
        self._open_spinner.start()
        self._open_status.configure(text="Deriving key…", text_color=C["muted"])
        self._result_card.pack_forget()

        def _run():
            result = open_vault(path, pw)
            self.after(0, lambda: self._on_open_done(result))

        threading.Thread(target=_run, daemon=True).start()

    def _on_open_done(self, result: OpenResult):
        self._open_spinner.stop()
        self._open_btn.configure(state="normal")

        if not result.success:
            self._open_status.configure(text=f"✕  {result.error}", text_color=C["error"])
            return

        self._open_result = result
        self._open_password.clear()

        # Show result card
        color  = C["outer"] if result.compartment == "outer" else C["hidden"]
        label  = "Compartment A" if result.compartment == "outer" else "Compartment B"
        count  = len(result.files)

        self._result_badge.configure(text=f"✓  {label} unlocked", text_color=color)
        self._result_count.configure(text=f"{count} file{'s' if count != 1 else ''} found")
        self._open_status.configure(text="", text_color=C["muted"])

        # Populate file list
        for w in self._file_list_frame.winfo_children():
            w.destroy()

        if not result.files:
            ctk.CTkLabel(
                self._file_list_frame, text="(empty compartment)",
                font=("Segoe UI", 10), text_color=C["muted"],
            ).grid(row=0, column=0, pady=10)
        else:
            for i, fname in enumerate(result.files):
                ctk.CTkLabel(
                    self._file_list_frame,
                    text=f"  {fname}",
                    font=("Segoe UI", 11), text_color=C["text"],
                    anchor="w",
                ).grid(row=i, column=0, sticky="ew", pady=1)

        self._result_card.pack(fill="x", pady=(8, 0))

    # ── Extract worker ────────────────────────────────────────────────

    def _start_extract(self):
        if self._open_result is None or not self._open_result.success:
            return

        out_dir = self._extract_path_var.get().strip()
        if not out_dir:
            self._extract_status.configure(
                text="Choose an output folder first.", text_color=C["warn"])
            return

        self._extract_btn.configure(state="disabled")
        self._extract_status.configure(text="Extracting…", text_color=C["muted"])

        result = self._open_result

        def _run():
            try:
                paths = extract_files(result, out_dir)
                self.after(0, lambda: self._on_extract_done(paths))
            except Exception as exc:
                self.after(0, lambda: self._on_extract_error(str(exc)))

        threading.Thread(target=_run, daemon=True).start()

    def _on_extract_done(self, paths: list[str]):
        self._extract_btn.configure(state="normal")
        self._extract_status.configure(
            text=f"✓  {len(paths)} file(s) extracted.", text_color=C["success"])

    def _on_extract_error(self, msg: str):
        self._extract_btn.configure(state="normal")
        self._extract_status.configure(text=f"✕  {msg}", text_color=C["error"])

    # ──────────────────────────────────────────────────────────────────────
    # ABOUT TAB
    # ──────────────────────────────────────────────────────────────────────

    def _build_about_tab(self, tab):
        tab.configure(fg_color=C["bg"])

        scroll = ctk.CTkScrollableFrame(tab, fg_color="transparent")
        scroll.pack(fill="both", expand=True)

        def _section(title: str, color: str = C["text"]):
            ctk.CTkLabel(
                scroll, text=title,
                font=("Segoe UI", 13, "bold"), text_color=color, anchor="w",
            ).pack(fill="x", padx=20, pady=(18, 4))
            ctk.CTkFrame(scroll, height=1, fg_color=C["border"]).pack(
                fill="x", padx=20, pady=(0, 8))

        def _para(text: str):
            ctk.CTkLabel(
                scroll, text=text,
                font=("Segoe UI", 11), text_color=C["muted"],
                justify="left", anchor="w", wraplength=820,
            ).pack(fill="x", padx=20, pady=(0, 6))

        def _kv(key: str, value: str):
            row = ctk.CTkFrame(scroll, fg_color="transparent")
            row.pack(fill="x", padx=20, pady=2)
            ctk.CTkLabel(
                row, text=key, width=180, anchor="w",
                font=("Segoe UI", 11, "bold"), text_color=C["text"],
            ).pack(side="left")
            ctk.CTkLabel(
                row, text=value, anchor="w",
                font=("Segoe UI", 11), text_color=C["muted"],
            ).pack(side="left")

        # ── Header ────────────────────────────────────────────────────
        ctk.CTkLabel(
            scroll, text="DeniableVault",
            font=("Segoe UI", 22, "bold"), text_color=C["text"],
        ).pack(anchor="w", padx=20, pady=(16, 2))

        ctk.CTkLabel(
            scroll, text="Two keys. One vault. Zero evidence.",
            font=("Segoe UI", 13), text_color=C["hidden"],
        ).pack(anchor="w", padx=20, pady=(0, 6))

        ctk.CTkLabel(
            scroll, text="github.com/AML-COL/DeniableVault",
            font=("Segoe UI", 11), text_color=C["outer"],
        ).pack(anchor="w", padx=20, pady=(0, 10))

        # ── What is plausible deniability ─────────────────────────────
        _section("What is Plausible Deniability?", C["outer"])
        _para(
            "A DeniableVault file holds two independent encrypted compartments inside a single file. "
            "Each compartment has its own password and contains its own set of files. "
            "The vault header contains no magic bytes, no version number, no compartment count — "
            "it is indistinguishable from random data without the correct password."
        )
        _para(
            "If you are compelled to reveal a password, you hand over the outer compartment password. "
            "The outer compartment opens and shows plausible decoy files. "
            "The existence of the hidden compartment cannot be cryptographically proven."
        )

        # ── Technical implementation ──────────────────────────────────
        _section("Technical Implementation", C["hidden"])
        _kv("Key Derivation",   "Argon2id — time=3, memory=64 MB, parallelism=4")
        _kv("Encryption",       "AES-256-GCM (authenticated, 128-bit tag)")
        _kv("Nonces",           "12-byte, randomly generated per vault creation")
        _kv("Compartment split","Fixed: (vault_size − 64) / 2 bytes each")
        _kv("Padding",          "Random bytes fill unused space inside each section")
        _kv("File archive",     "DEFLATE-compressed ZIP, prepended with 4-byte length")
        _kv("Header",           "64 bytes: KDF salt (32) + nonces (24) + random filler (8)")

        _para(
            "Wrong-password detection is handled entirely by AES-GCM authentication. "
            "An incorrect key produces an InvalidTag exception — the app never stores "
            "any reference data or checksum that could confirm a password."
        )

        # ── Limitations ───────────────────────────────────────────────
        _section("Limitations & Honest Warnings", C["warn"])
        _para(
            "• Filesystem metadata: the vault file's modification timestamp updates on every save. "
            "Repeated writes are visible to anyone with access to the filesystem."
        )
        _para(
            "• Known-vault attacks: if an adversary already knows you use DeniableVault and has the "
            "outer password, they may apply legal pressure to demand the second password. "
            "PD is a cryptographic property — it does not protect against coercion once the tool is known."
        )
        _para(
            "• Memory: decrypted plaintext lives in RAM during open/extract operations. "
            "It is not explicitly zeroed after use (Python's GC handles deallocation)."
        )
        _para(
            "• SSD wear-leveling: vault file overwrites are not guaranteed to reach the physical "
            "NAND cells previously used. Use full-disk encryption (BitLocker/LUKS) as a baseline."
        )

        ctk.CTkFrame(scroll, height=30, fg_color="transparent").pack()
