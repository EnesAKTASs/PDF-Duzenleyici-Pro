"""Fare etkileşimi, kalem/şekil/silgi, birleşik Undo/Redo, FreeText, yapışkan not ve metin seçimi."""

from pdf_editor.ui.reader._shared import *  # noqa: F401, F403


class ReaderInteractionMixin:
    """Fare etkileşimi, kalem/şekil/silgi, birleşik Undo/Redo, FreeText, yapışkan not ve metin seçimi."""

    # ======================== 8. FARE ETKİLEŞİMİ & ANOTASYON SEÇİMİ ========================
    def _find_page_at(self, cx: float, cy: float) -> int | None:
        for i, p in enumerate(self._rendered_pages):
            if p["x"] <= cx <= p["x"] + p["w"] and p["y"] <= cy <= p["y"] + p["h"]:
                return i
        return None

    def _find_sticky_at(self, p_entry: dict, cx: float, cy: float) -> dict | None:
        for st in p_entry.get("sticky_annots", ()):
            ax0, ay0, ax1, ay1 = st["rect"]
            if (ax0 - 6) <= cx <= (ax1 + 6) and (ay0 - 6) <= cy <= (ay1 + 6):
                return st
        return None

    def _find_freetext_at(self, p_entry: dict, cx: float, cy: float) -> dict | None:
        for ft in p_entry.get("freetext_annots", ()):
            ax0, ay0, ax1, ay1 = ft["rect"]
            if (ax0 - 5) <= cx <= (ax1 + 5) and (ay0 - 5) <= cy <= (ay1 + 5):
                return ft
        return None

    def _hit_freetext_border(self, ft_rect: tuple[float, float, float, float], cx: float, cy: float, tol: float = 9.0) -> bool:
        ax0, ay0, ax1, ay1 = ft_rect
        if not ((ax0 - tol) <= cx <= (ax1 + tol) and (ay0 - tol) <= cy <= (ay1 + tol)):
            return False
        near_lr = abs(cx - ax0) <= tol or abs(cx - ax1) <= tol
        near_tb = abs(cy - ay0) <= tol or abs(cy - ay1) <= tol
        return near_lr or near_tb

    def _on_canvas_hover(self, event):
        if self._active_stroke is not None or self._active_shape is not None or self._erasing_drag or self._drag_annot is not None or self._is_panning:
            return
        cx = self.canvas.canvasx(event.x)
        cy = self.canvas.canvasy(event.y)
        p_idx = self._find_page_at(cx, cy)

        hovered_xref = None
        hover_rect = None
        hover_color = "#3B82F6"
        hover_is_ft = False
        hovered_link = None
        if self._space_pan_down:
            new_cursor = "fleur"
        elif self.interaction_mode == "pen":
            new_cursor = "circle" if self.pen_eraser_mode else "pencil"
        elif self.interaction_mode == "shape":
            new_cursor = "circle" if self.pen_eraser_mode else "tcross"
        elif self.interaction_mode == "freetext":
            new_cursor = "tcross"
        elif self.interaction_mode == "sticky":
            new_cursor = "plus"
        else:
            new_cursor = "xterm"

        if not self._space_pan_down and p_idx is not None:
            p_entry = self._rendered_pages[p_idx]
            if self.interaction_mode in ("pen", "shape"):
                if self.pen_eraser_mode:
                    hit_ink = find_ink_at(p_entry, cx, cy)
                    if hit_ink is not None:
                        hovered_xref = hit_ink["xref"]
                        hover_rect = hit_ink["rect"]
                        hover_color = "#DC2626"
                        new_cursor = "hand2"
            elif self.interaction_mode != "edit_text":
                hit_st = self._find_sticky_at(p_entry, cx, cy)
                if hit_st is not None:
                    hovered_xref = hit_st["xref"]
                    hover_rect = hit_st["rect"]
                    hover_color = "#D97706"
                    new_cursor = "hand2"
                else:
                    hit_ft = self._find_freetext_at(p_entry, cx, cy)
                    if hit_ft is not None:
                        hovered_xref = hit_ft["xref"]
                        hover_rect = hit_ft["rect"]
                        hover_color = "#0284C7"
                        hover_is_ft = True
                        new_cursor = "fleur" if self._hit_freetext_border(hit_ft["rect"], cx, cy) else "hand2"
                    elif self.interaction_mode == "select":
                        hit_lnk = self._find_link_at(p_entry, cx, cy)
                        if hit_lnk is not None:
                            hovered_link = (p_entry["page_idx"], hit_lnk["rect"], hit_lnk.get("label", ""))
                            new_cursor = "hand2"

        self._set_canvas_cursor(new_cursor)

        if hovered_xref != self._last_hover_xref:
            self.canvas.delete("annot_hover")
            self._last_hover_xref = hovered_xref
            if hover_rect is not None:
                hx0, hy0, hx1, hy1 = hover_rect
                self.canvas.create_rectangle(
                    hx0 - 4,
                    hy0 - 4,
                    hx1 + 4,
                    hy1 + 4,
                    outline=hover_color,
                    width=1.8 if hover_is_ft else 1.5,
                    dash=(5, 3) if hover_is_ft else (4, 3),
                    tags="annot_hover",
                )
                if hover_is_ft:
                    for kx, ky in ((hx0 - 4, hy0 - 4), (hx1 + 4, hy0 - 4), (hx0 - 4, hy1 + 4), (hx1 + 4, hy1 + 4)):
                        self.canvas.create_rectangle(
                            kx - 3,
                            ky - 3,
                            kx + 3,
                            ky + 3,
                            fill="#FFFFFF",
                            outline=hover_color,
                            width=1.5,
                            tags="annot_hover",
                        )

        hover_link_sig = (hovered_link[0], hovered_link[1]) if hovered_link is not None else None
        if hover_link_sig != self._last_hover_link:
            self.canvas.delete("link_hover")
            self._last_hover_link = hover_link_sig
            if hovered_link is not None:
                _, (lx0, ly0, lx1, ly1), l_lbl = hovered_link
                self.canvas.create_line(
                    lx0,
                    ly1 + 1,
                    lx1,
                    ly1 + 1,
                    fill="#2563EB",
                    width=1.6,
                    tags="link_hover",
                )
                self.canvas.create_rectangle(
                    lx0 - 1,
                    ly0 - 1,
                    lx1 + 1,
                    ly1 + 1,
                    outline="#93C5FD",
                    width=1.0,
                    dash=(3, 2),
                    tags="link_hover",
                )
                self._link_hover_status_active = True
                self.status_label.configure(text=f"🔗 Bağlantı: {l_lbl}")
            elif self._link_hover_status_active:
                self._link_hover_status_active = False
                if self.doc is not None:
                    self.status_label.configure(text=f"Sayfa {self.current_page + 1} / {self.total_pages}")

    @staticmethod
    def _find_link_at(p_entry: dict, cx: float, cy: float) -> dict | None:
        for lnk in reversed(p_entry.get("links", ())):
            lx0, ly0, lx1, ly1 = lnk["rect"]
            if (lx0 - 1.0) <= cx <= (lx1 + 1.0) and (ly0 - 1.0) <= cy <= (ly1 + 1.0):
                return lnk
        return None

    def _push_nav_history(self):
        if self.doc is None:
            return
        try:
            y_frac = float(self.canvas.yview()[0])
        except Exception:
            y_frac = 0.0
        state = (self.current_page, y_frac)
        if not self._nav_history or self._nav_history[-1][0] != state[0] or abs(self._nav_history[-1][1] - state[1]) > 0.002:
            self._nav_history.append(state)
            if len(self._nav_history) > 40:
                self._nav_history = self._nav_history[-40:]

    def _navigate_back_link(self, _event=None):
        if self.doc is None or not self._nav_history:
            return
        prev_page, prev_y = self._nav_history.pop()
        if 0 <= prev_page < self.total_pages:
            self.go_to_page(prev_page)
            if self.view_mode == "continuous" and len(self._continuous_layout) == self.total_pages:
                self.canvas.yview_moveto(max(0.0, min(1.0, prev_y)))
                self._sync_continuous_visible_pages(force=False)
                self.current_page = prev_page
                self._update_page_indicator(prev_page)
            self.status_label.configure(text=f"↩ Önceki konuma dönüldü (Sayfa {prev_page + 1}).")

    def _jump_to_internal_dest(self, target_p: int, to_y: float | None = None):
        if self.doc is None or not (0 <= target_p < self.total_pages):
            return
        self._push_nav_history()
        self.go_to_page(target_p)
        if to_y is not None:
            pg = self.doc[target_p]
            pg_h = max(1.0, float(pg.rect.height))
            del pg
            frac_in_page = max(0.0, min(1.0, float(to_y) / pg_h))
            if self.view_mode == "continuous" and len(self._continuous_layout) == self.total_pages:
                target_box = self._continuous_layout[target_p]
                target_y = target_box["y"] + frac_in_page * target_box["h"] - 24
                self.canvas.yview_moveto(max(0.0, min(1.0, target_y / max(1.0, self._continuous_total_h))))
                self._sync_continuous_visible_pages(force=False)
                self.current_page = target_p
                self._update_page_indicator(target_p)
            else:
                y0, y1 = self.canvas.yview()
                if (y1 - y0) < 0.99:
                    self.canvas.yview_moveto(max(0.0, frac_in_page - 0.04))
        self.status_label.configure(text=f"↪ Sayfa {target_p + 1} konumuna gidildi (Geri: Alt+Sol).")

    def _follow_pdf_link(self, lnk: dict):
        if self.doc is None or not lnk:
            return
        kind = lnk.get("kind")
        if kind == "goto":
            self._jump_to_internal_dest(lnk["page"], lnk.get("to_y"))
            return
        if kind == "named":
            name = (lnk.get("name") or "").strip()
            low = name.lower()
            if low == "goback":
                self._navigate_back_link()
                return
            if low == "nextpage":
                self._push_nav_history()
                self.next_page()
                return
            if low == "prevpage":
                self._push_nav_history()
                self.prev_page()
                return
            if low == "firstpage":
                self._jump_to_internal_dest(0, None)
                return
            if low == "lastpage" and self.total_pages > 0:
                self._jump_to_internal_dest(self.total_pages - 1, None)
                return
            try:
                names = self.doc.resolve_names()
                dest = names.get(name) if isinstance(names, dict) else None
                if isinstance(dest, dict) and isinstance(dest.get("page"), int):
                    to_pt = dest.get("to")
                    to_y = float(to_pt[1]) if isinstance(to_pt, (tuple, list)) and len(to_pt) >= 2 else (
                        float(to_pt.y) if hasattr(to_pt, "y") else None
                    )
                    self._jump_to_internal_dest(dest["page"], to_y)
                    return
            except Exception:
                pass
            self.status_label.configure(text=f"Bağlantı hedefi çözümlenemedi: {name}")
            return
        if kind == "uri":
            uri = (lnk.get("uri") or "").strip()
            parsed = urlparse(uri)
            if parsed.scheme.lower() not in ("http", "https", "mailto"):
                messagebox.showwarning(
                    "Güvenli Olmayan Bağlantı",
                    f"Güvenlik nedeniyle yalnızca web (http/https) ve e-posta (mailto) bağlantıları açılabilir:\n\n{uri}",
                )
                return
            confirmed = messagebox.askyesno(
                "Harici Bağlantıyı Aç",
                f"Bu PDF içindeki harici bağlantıyı varsayılan tarayıcınızda açmak istiyor musunuz?\n\n{uri}",
            )
            if confirmed:
                webbrowser.open(uri, new=2)
                self.status_label.configure(text=f"🌐 Bağlantı tarayıcıda açıldı: {uri[:60]}")
            else:
                self.status_label.configure(text="Bağlantı açma iptal edildi.")

    def _on_pan_start(self, event):
        self._is_panning = True
        self.canvas.scan_mark(event.x, event.y)
        self._set_canvas_cursor("fleur")

    def _on_pan_move(self, event):
        if self._is_panning:
            self.canvas.scan_dragto(event.x, event.y, gain=1)

    def _on_pan_end(self, _event=None):
        if self._is_panning:
            self._is_panning = False
            self._restore_mode_cursor()

    def _restore_mode_cursor(self):
        if self._space_pan_down:
            self._set_canvas_cursor("fleur")
        elif self.interaction_mode == "pen":
            self._set_canvas_cursor("circle" if self.pen_eraser_mode else "pencil")
        elif self.interaction_mode == "shape":
            self._set_canvas_cursor("circle" if self.pen_eraser_mode else "tcross")
        elif self.interaction_mode == "freetext":
            self._set_canvas_cursor("tcross")
        elif self.interaction_mode == "sticky":
            self._set_canvas_cursor("plus")
        else:
            self._set_canvas_cursor("xterm")

    def _on_canvas_left_down(self, event):
        if self._space_pan_down:
            self._on_pan_start(event)
            return

        cx = self.canvas.canvasx(event.x)
        cy = self.canvas.canvasy(event.y)
        p_idx = self._find_page_at(cx, cy)

        if p_idx is None:
            self._clear_selection()
            self._close_sticky_popup()
            self._close_freetext_editor()
            return

        p_entry = self._rendered_pages[p_idx]

        if self.interaction_mode == "pen":
            self._close_sticky_popup()
            self._close_freetext_editor()
            self._close_selection_toolbar()
            if self.pen_eraser_mode:
                self._erasing_drag = True
                self._erase_ink_at(p_entry, cx, cy)
            else:
                self._start_pen_stroke(p_idx, p_entry, cx, cy)
            return

        if self.interaction_mode == "shape":
            self._close_sticky_popup()
            self._close_freetext_editor()
            self._close_selection_toolbar()
            if self.pen_eraser_mode:
                self._erasing_drag = True
                self._erase_ink_at(p_entry, cx, cy)
            else:
                self._start_shape_draw(p_entry, cx, cy)
            return

        if self.interaction_mode == "sticky":
            hit_sticky = self._find_sticky_at(p_entry, cx, cy)
            if hit_sticky is not None:
                self._close_freetext_editor()
                self._toggle_sticky_bubble(p_entry["page_idx"], hit_sticky, event.x_root, event.y_root)
            else:
                self._close_freetext_editor()
                self._create_new_sticky_note(p_entry, cx, cy, event.x_root, event.y_root)
            return

        if self.interaction_mode == "edit_text":
            self._close_sticky_popup()
            self._close_freetext_editor()
            self._close_inline_text_editor()
            self._handle_edit_text_click(p_idx, p_entry, cx, cy)
            return

        if self.interaction_mode == "freetext":
            hit_sticky = self._find_sticky_at(p_entry, cx, cy)
            if hit_sticky is not None:
                self._close_freetext_editor()
                self._toggle_sticky_bubble(p_entry["page_idx"], hit_sticky, event.x_root, event.y_root)
                return
            self._close_sticky_popup()
            hit_ft = self._find_freetext_at(p_entry, cx, cy)
            if hit_ft is not None:
                ax0, ay0, ax1, ay1 = hit_ft["rect"]
                self._drag_annot = {
                    "kind": "freetext",
                    "page_idx": p_entry["page_idx"],
                    "annot": hit_ft,
                    "start_cx": cx,
                    "start_cy": cy,
                    "offset_x": cx - ax0,
                    "offset_y": cy - ay0,
                    "w": max(24.0, ax1 - ax0),
                    "h": max(18.0, ay1 - ay0),
                    "root_x": event.x_root,
                    "root_y": event.y_root,
                    "moved": False,
                }
                return
            self._open_freetext_editor(p_entry, cx, cy, event.x_root, event.y_root, existing_ft=None)
            return

        # Metin Seç modunda: Yapışkan Not veya Metin Kutusu üzerinde basıldıysa tıklama=aç, sürükleme=taşı
        hit_sticky = self._find_sticky_at(p_entry, cx, cy)
        if hit_sticky is not None:
            self._clear_selection()
            self._close_freetext_editor()
            ax0, ay0, ax1, ay1 = hit_sticky["rect"]
            self._drag_annot = {
                "kind": "sticky",
                "page_idx": p_entry["page_idx"],
                "annot": hit_sticky,
                "start_cx": cx,
                "start_cy": cy,
                "offset_x": cx - ax0,
                "offset_y": cy - ay0,
                "w": max(20.0, ax1 - ax0),
                "h": max(20.0, ay1 - ay0),
                "root_x": event.x_root,
                "root_y": event.y_root,
                "moved": False,
            }
            return

        hit_ft = self._find_freetext_at(p_entry, cx, cy)
        if hit_ft is not None:
            self._clear_selection()
            self._close_sticky_popup()
            ax0, ay0, ax1, ay1 = hit_ft["rect"]
            self._drag_annot = {
                "kind": "freetext",
                "page_idx": p_entry["page_idx"],
                "annot": hit_ft,
                "start_cx": cx,
                "start_cy": cy,
                "offset_x": cx - ax0,
                "offset_y": cy - ay0,
                "w": max(24.0, ax1 - ax0),
                "h": max(18.0, ay1 - ay0),
                "root_x": event.x_root,
                "root_y": event.y_root,
                "moved": False,
            }
            return

        self._close_sticky_popup()
        self._close_freetext_editor()
        self._press_pos = (cx, cy, event.x_root, event.y_root)
        self._on_selection_start(p_idx, cx, cy)

    # ======================== 8b. SERBEST KALEM ÇİZİM & SİLGİ MOTORU ========================
    def _start_pen_stroke(self, p_idx: int, p_entry: dict, cx: float, cy: float):
        self.canvas.delete("active_ink_preview")
        px = max(p_entry["x"], min(cx, p_entry["x"] + p_entry["w"]))
        py = max(p_entry["y"], min(cy, p_entry["y"] + p_entry["h"]))
        dpt = pymupdf.Point(px - p_entry["x"], py - p_entry["y"]) * p_entry["inv_pix_mat"]
        self._active_stroke = {
            "p_idx": p_idx,
            "page_idx": p_entry["page_idx"],
            "points": [(px, py)],
            "flat_coords": [px, py],
            "disp_pts": [(float(dpt.x), float(dpt.y))],
            "dpi": p_entry["dpi"],
            "line_id": None,
            "dot_id": None,
        }
        self._draw_live_pen_segment(p_entry["dpi"], (px, py), (px, py), is_dot=True)

    def _draw_live_pen_segment(self, dpi: int, p0: tuple[float, float], p1: tuple[float, float], is_dot: bool = False):
        scale_px = dpi / 72.0
        px_w = max(1.5, self.pen_width * scale_px)
        x0, y0 = p0
        x1, y1 = p1

        if self.pen_nib == "calligraphy":
            half_w = max(self.pen_width * 0.85, 2.5) * scale_px
            ux = half_w * 0.70710678
            uy = -half_w * 0.70710678
            if is_dot:
                pts = [x0 - ux, y0 - uy, x0 + ux, y0 + uy, x0 + ux + 1.5, y0 + uy + 1.5, x0 - ux + 1.5, y0 - uy + 1.5]
            else:
                cross = (x1 - x0) * (2.0 * uy) - (y1 - y0) * (2.0 * ux)
                if abs(cross) < 1e-3:
                    nx, ny = -uy * 0.35, ux * 0.35
                    pts = [x0 - ux - nx, y0 - uy - ny, x0 + ux - nx, y0 + uy - ny, x1 + ux + nx, y1 + uy + ny, x1 - ux + nx, y1 - uy + ny]
                else:
                    pts = [x0 - ux, y0 - uy, x0 + ux, y0 + uy, x1 + ux, y1 + uy, x1 - ux, y1 - uy]
            self.canvas.create_polygon(*pts, fill=self.pen_color, outline=self.pen_color, tags="active_ink_preview")
            return

        if is_dot and self._active_stroke is not None:
            if self.pen_nib == "highlighter":
                r = max(px_w * 2.8, 10.0 * scale_px) * 0.5
                self._active_stroke["dot_id"] = self.canvas.create_rectangle(
                    x0 - r, y0 - r, x0 + r, y0 + r,
                    fill=self.pen_color, outline="", stipple="gray50", tags="active_ink_preview",
                )
            else:
                r = px_w * 0.5
                self._active_stroke["dot_id"] = self.canvas.create_oval(
                    x0 - r, y0 - r, x0 + r, y0 + r,
                    fill=self.pen_color, outline="", tags="active_ink_preview",
                )
            return

        if self._active_stroke is None:
            return
        if self._active_stroke.get("dot_id") is not None:
            self.canvas.delete(self._active_stroke["dot_id"])
            self._active_stroke["dot_id"] = None

        flat = self._active_stroke["flat_coords"]
        line_id = self._active_stroke.get("line_id")
        if line_id is not None and len(flat) <= 240:
            self.canvas.coords(line_id, *flat)
            return
        if line_id is not None and len(flat) > 240:
            # Çok uzun çizgilerde O(N²) Tcl koordinat kopyasını önlemek için son noktadan yeni parça başlat
            flat[:] = flat[-4:]

        kwargs = {"fill": self.pen_color, "joinstyle": tk.ROUND, "tags": "active_ink_preview"}
        if self.pen_nib == "highlighter":
            kwargs["width"] = max(px_w * 2.8, 10.0 * scale_px)
            kwargs["capstyle"] = tk.PROJECTING
            kwargs["stipple"] = "gray50"
        elif self.pen_nib == "dashed":
            kwargs["width"] = px_w
            kwargs["capstyle"] = tk.ROUND
            kwargs["dash"] = (max(4, int(round(px_w * 3.0))), max(3, int(round(px_w * 2.0))))
        elif self.pen_nib == "dotted":
            kwargs["width"] = px_w
            kwargs["capstyle"] = tk.ROUND
            kwargs["dash"] = (1, max(4, int(round(px_w * 2.4))))
        else:
            kwargs["width"] = px_w
            kwargs["capstyle"] = tk.ROUND

        self._active_stroke["line_id"] = self.canvas.create_line(*flat, **kwargs)

    def _continue_pen_stroke(self, cx: float, cy: float):
        if self._active_stroke is None:
            return
        p_entry = self._get_rendered_page_by_id(self._active_stroke["page_idx"])
        if p_entry is None:
            return
        px = max(p_entry["x"], min(cx, p_entry["x"] + p_entry["w"]))
        py = max(p_entry["y"], min(cy, p_entry["y"] + p_entry["h"]))
        pts = self._active_stroke["points"]
        lx, ly = pts[-1]
        if (px - lx) ** 2 + (py - ly) ** 2 < 2.25:
            return
        pts.append((px, py))
        self._active_stroke["flat_coords"].extend((px, py))
        dpt = pymupdf.Point(px - p_entry["x"], py - p_entry["y"]) * p_entry["inv_pix_mat"]
        self._active_stroke["disp_pts"].append((float(dpt.x), float(dpt.y)))
        self._draw_live_pen_segment(self._active_stroke["dpi"], (lx, ly), (px, py))

    def _finish_pen_stroke(self):
        if self._active_stroke is None:
            return
        stroke = self._active_stroke
        self._active_stroke = None
        self.canvas.delete("active_ink_preview")

        if self.doc is None:
            return
        p_entry = self._get_rendered_page_by_id(stroke["page_idx"])
        if p_entry is None:
            return
        try:
            p_idx = stroke["page_idx"]
            before = self._capture_pages_for_history([p_idx], include_contents=False)
            new_xref = create_ink_annot(
                self.doc,
                p_entry,
                stroke["points"],
                self.pen_color,
                self.pen_width,
                self.pen_nib,
                disp_pts_override=stroke.get("disp_pts"),
            )
            after = self._capture_pages_for_history([p_idx], include_contents=False)
            self._cmd_history.record("Kalem çizimi", before, after)
            self._ink_undo_stack.append((p_idx, new_xref))
            self._commit_page_edit(p_idx)
        except Exception as e:
            messagebox.showerror("Hata", f"Kalem çizimi eklenemedi:\n{e}")

    def _start_shape_draw(self, p_entry: dict, cx: float, cy: float):
        self.canvas.delete("active_shape_preview")
        px = max(p_entry["x"], min(cx, p_entry["x"] + p_entry["w"]))
        py = max(p_entry["y"], min(cy, p_entry["y"] + p_entry["h"]))
        dpt = pymupdf.Point(px - p_entry["x"], py - p_entry["y"]) * p_entry["inv_pix_mat"]
        self._active_shape = {
            "page_idx": p_entry["page_idx"],
            "kind": self.shape_kind,
            "start_cx": px,
            "start_cy": py,
            "end_cx": px,
            "end_cy": py,
            "start_disp": (float(dpt.x), float(dpt.y)),
            "end_disp": (float(dpt.x), float(dpt.y)),
            "dpi": p_entry["dpi"],
        }

    def _continue_shape_draw(self, cx: float, cy: float, shift_down: bool = False):
        sh = self._active_shape
        if sh is None:
            return
        p_entry = self._get_rendered_page_by_id(sh["page_idx"])
        if p_entry is None:
            return
        min_x, max_x = p_entry["x"], p_entry["x"] + p_entry["w"]
        min_y, max_y = p_entry["y"], p_entry["y"] + p_entry["h"]
        px = max(min_x, min(cx, max_x))
        py = max(min_y, min(cy, max_y))
        sx, sy = sh["start_cx"], sh["start_cy"]
        kind = sh["kind"]

        if shift_down:
            if kind in ("rect", "ellipse"):
                side = max(abs(px - sx), abs(py - sy))
                px = sx + (side if px >= sx else -side)
                py = sy + (side if py >= sy else -side)
            else:
                dx, dy = px - sx, py - sy
                ang = round(math.atan2(dy, dx) / (math.pi / 4.0)) * (math.pi / 4.0)
                dist = math.hypot(dx, dy)
                px = sx + dist * math.cos(ang)
                py = sy + dist * math.sin(ang)
            px = max(min_x, min(px, max_x))
            py = max(min_y, min(py, max_y))

        sh["end_cx"] = px
        sh["end_cy"] = py
        dpt = pymupdf.Point(px - p_entry["x"], py - p_entry["y"]) * p_entry["inv_pix_mat"]
        sh["end_disp"] = (float(dpt.x), float(dpt.y))

        self.canvas.delete("active_shape_preview")
        px_w = max(1.5, self.shape_width * (sh["dpi"] / 72.0))
        dash_opt = (6, 4) if self.shape_dashed else None
        if kind in ("rect", "ellipse"):
            x0, x1 = min(sx, px), max(sx, px)
            y0, y1 = min(sy, py), max(sy, py)
            kw = {
                "outline": self.shape_color,
                "width": px_w,
                "tags": "active_shape_preview",
            }
            if dash_opt:
                kw["dash"] = dash_opt
            if self.shape_filled:
                kw["fill"] = self.shape_color
                kw["stipple"] = "gray25"
            if kind == "rect":
                self.canvas.create_rectangle(x0, y0, x1, y1, **kw)
            else:
                self.canvas.create_oval(x0, y0, x1, y1, **kw)
        else:
            kw = {
                "fill": self.shape_color,
                "width": px_w,
                "capstyle": tk.ROUND,
                "tags": "active_shape_preview",
            }
            if dash_opt:
                kw["dash"] = dash_opt
            if kind in ("arrow_open", "arrow_closed"):
                kw["arrow"] = tk.LAST
                kw["arrowshape"] = (12, 15, 5)
            elif kind == "arrow_double":
                kw["arrow"] = tk.BOTH
                kw["arrowshape"] = (11, 14, 5)
            self.canvas.create_line(sx, sy, px, py, **kw)

    def _finish_shape_draw(self):
        if self._active_shape is None:
            return
        sh = self._active_shape
        self._active_shape = None
        self.canvas.delete("active_shape_preview")

        if self.doc is None:
            return
        p_entry = self._get_rendered_page_by_id(sh["page_idx"])
        if p_entry is None:
            return
        try:
            p_idx = sh["page_idx"]
            before = self._capture_pages_for_history([p_idx], include_contents=False)
            new_xref = create_shape_annot(
                self.doc,
                p_entry,
                sh["kind"],
                (sh["start_cx"], sh["start_cy"]),
                (sh["end_cx"], sh["end_cy"]),
                self.shape_color,
                self.shape_width,
                dashed=self.shape_dashed,
                filled=self.shape_filled,
                p1_disp_override=sh.get("start_disp"),
                p2_disp_override=sh.get("end_disp"),
            )
            after = self._capture_pages_for_history([p_idx], include_contents=False)
            self._cmd_history.record("Şekil / ok ekleme", before, after)
            self._ink_undo_stack.append((p_idx, new_xref))
            self._commit_page_edit(p_idx)
            self.status_label.configure(text="✓ Şekil / ok PDF'e eklendi (Silgi veya Ctrl+Z ile geri alınabilir).")
        except Exception as e:
            messagebox.showerror("Hata", f"Şekil eklenemedi:\n{e}")

    def _erase_ink_at(self, p_entry: dict, cx: float, cy: float) -> bool:
        hit_ink = find_ink_at(p_entry, cx, cy)
        if hit_ink is None or self.doc is None:
            return False
        xref = hit_ink["xref"]
        page_idx = p_entry["page_idx"]
        try:
            before = self._capture_pages_for_history([page_idx], include_contents=False)
            delete_annot_by_xref(self.doc, page_idx, xref)
            after = self._capture_pages_for_history([page_idx], include_contents=False)
            self._cmd_history.record("Çizim / işaret silme", before, after)
            self._ink_undo_stack = [item for item in self._ink_undo_stack if item != (page_idx, xref)]
            self._invalidate_page_cache(page_idx)
            self._mark_unsaved(True)
            self._refresh_single_rendered_page(page_idx)
            self._refresh_right_panel_tabs()
            self.status_label.configure(text="✓ Çizim / şekil silindi (Ctrl+Z ile geri alınabilir).")
            return True
        except Exception:
            return False

    def _capture_pages_for_history(
        self, page_indices: list[int], *, include_contents: bool = False
    ) -> list[PageSnapshot]:
        if self.doc is None:
            return []
        snaps: list[PageSnapshot] = []
        seen: set[int] = set()
        for p_idx in page_indices:
            if p_idx in seen or not (0 <= p_idx < self.total_pages):
                continue
            seen.add(p_idx)
            snaps.append(
                capture_page_snapshot(
                    self.doc,
                    p_idx,
                    self._sticky_cache,
                    self._freetext_meta,
                    include_contents=include_contents,
                )
            )
        return snaps

    def _apply_history_result(self, res, is_redo: bool):
        for p_idx in res.page_indices:
            if 0 <= p_idx < len(self._page_sizes_pt):
                pg = self.doc[p_idx]
                self._page_sizes_pt[p_idx] = (max(1.0, pg.rect.width), max(1.0, pg.rect.height))
                del pg
            self._invalidate_page_cache(p_idx, clear_text=res.clear_text)
        self._mark_unsaved(True)
        if res.layout_changed or len(res.page_indices) != 1:
            self.render_view()
        else:
            self._refresh_single_rendered_page(res.page_indices[0])
        self._refresh_right_panel_tabs()
        prefix = "↪ Yinelendi" if is_redo else "↩ Geri alındı"
        self.status_label.configure(text=f"{prefix}: {res.label}")

    def undo(self):
        if self.doc is None:
            return
        self._close_sticky_popup()
        self._close_freetext_editor()
        self._close_inline_text_editor()
        self._close_selection_toolbar()
        if self._cmd_history.can_undo:
            res = self._cmd_history.undo(self.doc, self._sticky_cache, self._freetext_meta)
            if res is not None:
                self._apply_history_result(res, is_redo=False)
                return
        # Yedek yol (yalnızca harici olarak _ink_undo_stack kullanılmışsa)
        if self._ink_undo_stack:
            page_idx, xref = self._ink_undo_stack.pop()
            if 0 <= page_idx < self.total_pages:
                try:
                    delete_annot_by_xref(self.doc, page_idx, xref)
                    self._invalidate_page_cache(page_idx)
                    self._mark_unsaved(True)
                    self._refresh_single_rendered_page(page_idx)
                    self._refresh_right_panel_tabs()
                    self.status_label.configure(text="↩ Son çizim / şekil geri alındı.")
                except Exception:
                    pass
        else:
            self.status_label.configure(text="Geri alınacak işlem yok.")

    def redo(self):
        if self.doc is None:
            return
        self._close_sticky_popup()
        self._close_freetext_editor()
        self._close_inline_text_editor()
        self._close_selection_toolbar()
        if not self._cmd_history.can_redo:
            self.status_label.configure(text="Yinelenecek işlem yok.")
            return
        res = self._cmd_history.redo(self.doc, self._sticky_cache, self._freetext_meta)
        if res is not None:
            self._apply_history_result(res, is_redo=True)

    def undo_last_ink(self):
        self.undo()

    # ======================== 9. METİN KUTUSU (FREETEXT) EDİTÖRÜ ========================
    def _close_freetext_editor(self):
        if self._freetext_popup is not None:
            try:
                self._freetext_popup.destroy()
            except Exception:
                pass
            self._freetext_popup = None

    def _open_freetext_editor(self, p_entry: dict, cx: float, cy: float, root_x: int, root_y: int, existing_ft: dict | None = None):
        self._close_freetext_editor()
        page_idx = p_entry["page_idx"]

        def on_apply(raw_text: str, meta_dict: dict, css_font: str, box_w_pts: float, box_h_pts: float):
            try:
                before = self._capture_pages_for_history([page_idx], include_contents=False)
                upsert_freetext_annot(
                    self.doc,
                    p_entry,
                    cx,
                    cy,
                    raw_text,
                    meta_dict,
                    css_font,
                    box_w_pts,
                    box_h_pts,
                    self._freetext_meta,
                    existing_ft=existing_ft,
                )
                after = self._capture_pages_for_history([page_idx], include_contents=False)
                self._cmd_history.record("Metin kutusu", before, after)
                self._close_freetext_editor()
                self._commit_page_edit(page_idx)
                self.status_label.configure(text="✓ Metin kutusu güncellendi (Ctrl+Z ile geri alınabilir).")
            except Exception as e:
                messagebox.showerror("Hata", f"Metin kutusu eklenemedi:\n{e}")

        def on_delete():
            if existing_ft is None:
                return
            try:
                before = self._capture_pages_for_history([page_idx], include_contents=False)
                delete_annot_by_xref(self.doc, page_idx, existing_ft["xref"])
                self._freetext_meta.pop(existing_ft["xref"], None)
                after = self._capture_pages_for_history([page_idx], include_contents=False)
                self._cmd_history.record("Metin kutusu silme", before, after)
                self._close_freetext_editor()
                self._commit_page_edit(page_idx)
                self.status_label.configure(text="✓ Metin kutusu silindi (Ctrl+Z ile geri alınabilir).")
            except Exception as e:
                messagebox.showerror("Hata", f"Silinemedi:\n{e}")

        self._freetext_popup = FreeTextEditorPopup(
            self,
            root_x=root_x,
            root_y=root_y,
            existing_ft=existing_ft,
            on_apply=on_apply,
            on_delete=on_delete,
            on_close=self._close_freetext_editor,
        )

    # ======================== 10. RENKLİ YAPIŞKAN NOT (KESİN KONUM & GARANTİLİ AÇ/KAPA) ========================
    def _create_new_sticky_note(self, p_entry: dict, cx: float, cy: float, root_x: int, root_y: int):
        page_idx = p_entry["page_idx"]
        before = self._capture_pages_for_history([page_idx], include_contents=False)
        new_xref, sticky_info = create_sticky_annot(self.doc, p_entry, cx, cy, self.sticky_color_key)

        self._sticky_cache[new_xref] = {
            "page_idx": page_idx,
            "content": "",
            "theme_key": self.sticky_color_key,
        }
        after = self._capture_pages_for_history([page_idx], include_contents=False)
        self._cmd_history.record("Yapışkan not ekleme", before, after)
        self._commit_page_edit(page_idx)
        self._open_sticky_bubble(page_idx, sticky_info, root_x, root_y)

    def _toggle_sticky_bubble(self, page_idx: int, sticky_info: dict, root_x: int, root_y: int):
        if self._sticky_popup is not None and self._open_sticky_xref == sticky_info["xref"]:
            self._close_sticky_popup()
        else:
            self._open_sticky_bubble(page_idx, sticky_info, root_x, root_y)

    def _save_active_sticky_content_if_open(self):
        if self._sticky_popup is not None and self._open_sticky_xref is not None:
            self._sticky_popup.save_content(rerender=False)

    def _close_sticky_popup(self):
        if self._sticky_popup is not None:
            self._save_active_sticky_content_if_open()
            try:
                self._sticky_popup.destroy()
            except Exception:
                pass
            self._sticky_popup = None
            self._open_sticky_xref = None

    def _open_sticky_bubble(self, page_idx: int, sticky_info: dict, root_x: int, root_y: int):
        self._close_sticky_popup()

        annot_xref = sticky_info["xref"]
        cached = self._sticky_cache.get(annot_xref)
        if cached is not None:
            live_content = cached["content"]
            theme_key = cached["theme_key"]
        else:
            live_content = sticky_info.get("content", "")
            live_color = sticky_info.get("color")
            if self.doc is not None:
                try:
                    a = self.doc[page_idx].load_annot(annot_xref)
                    live_content = a.info.get("content", "") or live_content
                    live_color = a.colors.get("stroke") or live_color
                except Exception:
                    pass
            theme_key = find_closest_sticky_theme(live_color)
            self._sticky_cache[annot_xref] = {
                "page_idx": page_idx,
                "content": live_content,
                "theme_key": theme_key,
            }

        def on_sync(xref: int, p_idx: int, text: str, t_key: str):
            prev = self._sticky_cache.get(xref, {}).get("content", "")
            self._sticky_cache[xref] = {"page_idx": p_idx, "content": text, "theme_key": t_key}
            if text != prev:
                self._mark_unsaved(True)

        def on_save(xref: int, p_idx: int, new_text: str, t_key: str, rerender: bool, force_unsaved: bool):
            if self.doc is None:
                return
            target_rgb = STICKY_THEMES[t_key]["rgb"]
            prev_entry = self._sticky_cache.get(xref, {})
            prev_cached = prev_entry.get("content", "")
            prev_theme = prev_entry.get("theme_key", t_key)
            changed = bool(force_unsaved or new_text != prev_cached or t_key != prev_theme)
            before = self._capture_pages_for_history([p_idx], include_contents=False) if changed else []
            self._sticky_cache[xref] = {"page_idx": p_idx, "content": new_text, "theme_key": t_key}
            if changed:
                self._mark_unsaved(True)

            page = self.doc[p_idx]
            try:
                annot = page.load_annot(xref)
                annot.set_info(content=new_text)
                annot.set_colors(stroke=target_rgb)
                annot.update()
                apply_modern_sticky_appearance(self.doc, annot, target_rgb)
                del annot
                self.doc.reload_page(page)
                if changed and before:
                    after = self._capture_pages_for_history([p_idx], include_contents=False)
                    self._cmd_history.record("Yapışkan not düzenleme", before, after)
                self._invalidate_page_cache(p_idx)
            except Exception:
                pass
            finally:
                del page

            for p_entry in self._rendered_pages:
                if p_entry["page_idx"] == p_idx:
                    for st in p_entry.get("sticky_annots", ()):
                        if st["xref"] == xref:
                            st["content"] = new_text
                            st["color"] = target_rgb
                            break

            if rerender:
                self._refresh_single_rendered_page(p_idx)
                self._refresh_right_panel_tabs()

        def on_delete(xref: int, p_idx: int):
            before = self._capture_pages_for_history([p_idx], include_contents=False)
            self._sticky_cache.pop(xref, None)
            try:
                delete_annot_by_xref(self.doc, p_idx, xref)
                after = self._capture_pages_for_history([p_idx], include_contents=False)
                self._cmd_history.record("Yapışkan not silme", before, after)
            except Exception:
                pass
            if self._sticky_popup is not None:
                try:
                    self._sticky_popup.destroy()
                except Exception:
                    pass
            self._sticky_popup = None
            self._open_sticky_xref = None
            self._commit_page_edit(p_idx)
            self.status_label.configure(text="✓ Yapışkan not silindi (Ctrl+Z ile geri alınabilir).")

        self._open_sticky_xref = annot_xref
        self._sticky_popup = StickyBubblePopup(
            self,
            annot_xref=annot_xref,
            page_idx=page_idx,
            live_content=live_content,
            theme_key=theme_key,
            root_x=root_x,
            root_y=root_y,
            on_sync=on_sync,
            on_save=on_save,
            on_delete=on_delete,
            on_close=self._close_sticky_popup,
        )

    # ======================== 11. GERÇEK SATIR AKIŞLI & SAYFALAR ARASI METİN SEÇİMİ ========================
    @staticmethod
    def _build_sel_lut(sel_rgba: tuple[int, int, int, int]) -> list[int]:
        sr, sg, sb, sa = sel_rgba
        alpha = sa / 255.0
        inv_a = 1.0 - alpha
        return (
            [min(255, max(0, int(round(v * inv_a + sr * alpha)))) for v in range(256)]
            + [min(255, max(0, int(round(v * inv_a + sg * alpha)))) for v in range(256)]
            + [min(255, max(0, int(round(v * inv_a + sb * alpha)))) for v in range(256)]
        )

    def _cancel_sel_drag_job(self):
        if self._sel_drag_job is not None:
            try:
                self.after_cancel(self._sel_drag_job)
            except Exception:
                pass
            self._sel_drag_job = None
        self._pending_drag_xy = None

    def _highlight_char_range(self, page_idx_in_list: int, lo: int, hi: int):
        if page_idx_in_list < 0 or page_idx_in_list >= len(self._rendered_pages):
            return
        page_idx = self._rendered_pages[page_idx_in_list]["page_idx"]
        self._last_sel_range = (page_idx_in_list, lo, hi)
        self._highlight_selection_spans([(page_idx, lo, hi)])

    def _highlight_selection_spans(self, spans: list[tuple[int, int, int]]):
        if not spans:
            return
        sel_sig = (
            tuple(spans),
            self.reading_theme,
            tuple((pe["page_idx"], pe["x"], pe["y"], pe["dpi"]) for pe in self._rendered_pages),
        )
        if sel_sig == self._drawn_sel_sig:
            return
        self._drawn_sel_sig = sel_sig

        self.canvas.delete("sel_overlay")
        self._sel_overlay_photos.clear()
        self._sel_overlay_photo = None
        sel_rgba = READING_THEMES.get(self.reading_theme, READING_THEMES["normal"])["sel_rgba"]
        lut_cache = getattr(self, "_sel_lut_cache", None)
        if lut_cache is None:
            lut_cache = {}
            self._sel_lut_cache = lut_cache
        sel_lut = lut_cache.get(sel_rgba)
        if sel_lut is None:
            sel_lut = self._build_sel_lut(sel_rgba)
            lut_cache[sel_rgba] = sel_lut

        for page_idx, lo, hi in spans:
            p = self._get_rendered_page_by_id(page_idx)
            if p is None or not p["chars"]:
                continue
            lo_c = max(0, min(lo, len(p["chars"]) - 1))
            hi_c = max(lo_c, min(hi, len(p["chars"]) - 1))
            px, py, pw, ph = p["x"], p["y"], p["w"], p["h"]
            line_rects = build_line_selection_rects(p["chars"], lo_c, hi_c)
            if not line_rects:
                continue

            base_img = p["img"]
            prev_bottom = -1
            prev_x0 = prev_x1 = -1
            for lx0, ly0, lx1, ly1 in line_rects:
                sx0 = max(0, int(lx0 - px) - 1)
                sy0 = max(0, int(ly0 - py) - 1)
                sx1 = min(pw, int(lx1 - px) + 2)
                sy1 = min(ph, int(ly1 - py) + 1)
                # Aynı dikey hizada 1px çakışan ardışık satırların çift koyulaşmasını önle
                if prev_bottom > sy0 and sx0 < prev_x1 and sx1 > prev_x0:
                    sy0 = prev_bottom
                if sx1 <= sx0 or sy1 <= sy0:
                    continue
                prev_bottom = sy1
                prev_x0, prev_x1 = sx0, sx1

                tinted = base_img.crop((sx0, sy0, sx1, sy1)).point(sel_lut)
                photo = ImageTk.PhotoImage(tinted)
                self._sel_overlay_photos.append(photo)
                if self._sel_overlay_photo is None:
                    self._sel_overlay_photo = photo

                self.canvas.create_image(
                    px + sx0,
                    py + sy0,
                    anchor="nw",
                    image=photo,
                    tags="sel_overlay",
                )

    def _page_raw_char_count(self, page_idx: int) -> int:
        p = self._get_rendered_page_by_id(page_idx)
        if p is not None:
            return len(p["chars"])
        if self.doc is None or not (0 <= page_idx < self.total_pages):
            return 0
        page = self.doc[page_idx]
        raw = self._get_cached_raw_text(page_idx, page)
        del page
        return len(raw[0])

    def _extract_text_for_spans(self, spans: list[tuple[int, int, int]]) -> str:
        if self.doc is None or not spans:
            return ""
        parts: list[str] = []
        for page_idx, lo, hi in spans:
            p = self._get_rendered_page_by_id(page_idx)
            if p is not None:
                chars = p["chars"]
            else:
                page = self.doc[page_idx]
                chars = self._get_cached_raw_text(page_idx, page)[0]
                del page
            if not chars:
                continue
            lo_c = max(0, min(lo, len(chars) - 1))
            hi_c = max(lo_c, min(hi, len(chars) - 1))
            seg = extract_selected_string(chars, lo_c, hi_c)
            if seg:
                parts.append(seg)
        return "\n".join(parts).strip()

    def _find_drag_target_char(self, cx: float, cy: float) -> tuple[int, int] | None:
        p_idx = self._find_page_at(cx, cy)
        if p_idx is not None:
            pe = self._rendered_pages[p_idx]
        elif self._rendered_pages:
            def _vert_dist(entry: dict) -> float:
                if entry["y"] <= cy <= entry["y"] + entry["h"]:
                    return 0.0
                return entry["y"] - cy if cy < entry["y"] else cy - (entry["y"] + entry["h"])

            pe = min(self._rendered_pages, key=_vert_dist)
        else:
            return None
        c_idx = find_nearest_char(pe, cx, cy)
        if c_idx is None:
            return None
        return pe["page_idx"], c_idx

    def _stop_sel_autoscroll(self):
        if self._sel_autoscroll_job is not None:
            try:
                self.after_cancel(self._sel_autoscroll_job)
            except Exception:
                pass
            self._sel_autoscroll_job = None

    def _schedule_sel_autoscroll(self, ev_x: float, ev_y: float):
        self._last_drag_xy = (ev_x, ev_y)
        if self.view_mode != "continuous" or self._sel_start_info is None:
            self._stop_sel_autoscroll()
            return
        canv_h = max(120, self.canvas.winfo_height())
        if 28 <= ev_y <= canv_h - 28:
            self._stop_sel_autoscroll()
            return
        if self._sel_autoscroll_job is None:
            self._sel_autoscroll_job = self.after(35, self._step_sel_autoscroll)

    def _step_sel_autoscroll(self):
        self._sel_autoscroll_job = None
        if self._sel_start_info is None or self.view_mode != "continuous" or self._last_drag_xy is None:
            return
        ev_x, ev_y = self._last_drag_xy
        canv_h = max(120, self.canvas.winfo_height())
        units = -2 if ev_y < 28 else (2 if ev_y > canv_h - 28 else 0)
        if units == 0:
            return
        self.canvas.yview_scroll(units, "units")
        self._sync_continuous_visible_pages(force=False)
        cx = self.canvas.canvasx(ev_x)
        cy = self.canvas.canvasy(ev_y)
        hit = self._find_drag_target_char(cx, cy)
        if hit is not None:
            p0, c0 = self._sel_start_info
            spans = compute_selection_spans(p0, c0, hit[0], hit[1], self._page_raw_char_count)
            if spans and spans != self._last_sel_spans:
                self._last_sel_spans = spans
                self._highlight_selection_spans(spans)
        self._sel_autoscroll_job = self.after(40, self._step_sel_autoscroll)

    def _on_selection_start(self, p_idx: int, cx: float, cy: float):
        self._clear_selection()
        p_entry = self._rendered_pages[p_idx]
        c_idx = find_nearest_char(p_entry, cx, cy)
        self._sel_start_info = (p_entry["page_idx"], c_idx) if c_idx is not None else None
        self._sel_anchor = self._sel_start_info

    def _on_selection_drag(self, event):
        if self._is_panning:
            self._on_pan_move(event)
            return

        cx = self.canvas.canvasx(event.x)
        cy = self.canvas.canvasy(event.y)

        if self._drag_annot is not None:
            drag = self._drag_annot
            if not drag["moved"] and math.hypot(cx - drag["start_cx"], cy - drag["start_cy"]) <= 5.0:
                return
            drag["moved"] = True
            self._close_sticky_popup()
            self._close_freetext_editor()
            self.canvas.delete("annot_drag_preview")
            nx0 = cx - drag["offset_x"]
            ny0 = cy - drag["offset_y"]
            self.canvas.create_rectangle(
                nx0,
                ny0,
                nx0 + drag["w"],
                ny0 + drag["h"],
                outline="#D97706" if drag["kind"] == "sticky" else "#0284C7",
                width=2,
                dash=(4, 3),
                tags="annot_drag_preview",
            )
            self.canvas.configure(cursor="fleur")
            return

        if self.interaction_mode == "pen":
            if self.pen_eraser_mode and self._erasing_drag:
                p_idx = self._find_page_at(cx, cy)
                if p_idx is not None:
                    self._erase_ink_at(self._rendered_pages[p_idx], cx, cy)
            elif self._active_stroke is not None:
                self._continue_pen_stroke(cx, cy)
            return

        if self.interaction_mode == "shape":
            if self.pen_eraser_mode and self._erasing_drag:
                p_idx = self._find_page_at(cx, cy)
                if p_idx is not None:
                    self._erase_ink_at(self._rendered_pages[p_idx], cx, cy)
            elif self._active_shape is not None:
                shift_down = bool(getattr(event, "state", 0) & 0x0001)
                self._continue_shape_draw(cx, cy, shift_down=shift_down)
            return

        if self._sel_start_info is None or self.interaction_mode != "select":
            return
        self._schedule_sel_autoscroll(event.x, event.y)
        self._pending_drag_xy = (cx, cy)
        if self._sel_drag_job is None:
            self._sel_drag_job = self.after(16, self._flush_pending_selection_drag)

    def _flush_pending_selection_drag(self):
        self._sel_drag_job = None
        if self._pending_drag_xy is None or self._sel_start_info is None or self.interaction_mode != "select":
            self._pending_drag_xy = None
            return
        cx, cy = self._pending_drag_xy
        self._pending_drag_xy = None
        hit = self._find_drag_target_char(cx, cy)
        if hit is None:
            return
        p0, c0 = self._sel_start_info
        spans = compute_selection_spans(p0, c0, hit[0], hit[1], self._page_raw_char_count)
        if not spans or spans == self._last_sel_spans:
            return
        self._last_sel_spans = spans
        if len(spans) == 1:
            p_list_idx = next((i for i, pe in enumerate(self._rendered_pages) if pe["page_idx"] == spans[0][0]), -1)
            if p_list_idx >= 0:
                self._last_sel_range = (p_list_idx, spans[0][1], spans[0][2])
        self._highlight_selection_spans(spans)

    def _on_selection_end(self, event):
        self._stop_sel_autoscroll()
        self._cancel_sel_drag_job()
        if self._is_panning:
            self._on_pan_end(event)
            return

        cx = self.canvas.canvasx(event.x)
        cy = self.canvas.canvasy(event.y)

        if self._drag_annot is not None:
            drag = self._drag_annot
            self._drag_annot = None
            self.canvas.delete("annot_drag_preview")
            p_entry = self._get_rendered_page_by_id(drag["page_idx"])
            if p_entry is None:
                return
            if drag["moved"]:
                try:
                    p_idx = p_entry["page_idx"]
                    before = self._capture_pages_for_history([p_idx], include_contents=False)
                    move_annot_to_canvas_pos(
                        self.doc,
                        p_entry,
                        drag["annot"]["xref"],
                        cx - drag["offset_x"],
                        cy - drag["offset_y"],
                        drag["w"],
                        drag["h"],
                    )
                    after = self._capture_pages_for_history([p_idx], include_contents=False)
                    self._cmd_history.record("Anotasyon taşıma", before, after)
                    self._commit_page_edit(p_idx)
                    self.status_label.configure(text="✓ Anotasyon yeni konumuna taşındı (Ctrl+Z ile geri alınabilir).")
                except Exception as e:
                    messagebox.showerror("Hata", f"Anotasyon taşınamadı:\n{e}")
            else:
                if drag["kind"] == "sticky":
                    self._toggle_sticky_bubble(p_entry["page_idx"], drag["annot"], drag["root_x"], drag["root_y"])
                else:
                    self._open_freetext_editor(p_entry, cx, cy, drag["root_x"], drag["root_y"], existing_ft=drag["annot"])
            return

        if self.interaction_mode == "pen":
            if self._erasing_drag:
                self._erasing_drag = False
            else:
                self._finish_pen_stroke()
            return

        if self.interaction_mode == "shape":
            if self._erasing_drag:
                self._erasing_drag = False
            else:
                self._finish_shape_draw()
            return

        if self.interaction_mode != "select":
            return

        if self._press_pos is not None:
            px0, py0, _, _ = self._press_pos
            self._press_pos = None
            if math.hypot(cx - px0, cy - py0) <= 4.0:
                p_idx_hit = self._find_page_at(cx, cy)
                if p_idx_hit is not None:
                    p_entry = self._rendered_pages[p_idx_hit]
                    hit_ft = self._find_freetext_at(p_entry, cx, cy)
                    if hit_ft is not None:
                        self._sel_start_info = None
                        self._clear_selection()
                        self._open_freetext_editor(p_entry, cx, cy, event.x_root, event.y_root, existing_ft=hit_ft)
                        return
                    hit_lnk = self._find_link_at(p_entry, cx, cy)
                    if hit_lnk is not None:
                        self._sel_start_info = None
                        self._clear_selection()
                        self._follow_pdf_link(hit_lnk)
                        return

        if self._sel_start_info is None:
            return
        p0, c0 = self._sel_start_info
        self._sel_start_info = None
        hit = self._find_drag_target_char(cx, cy)
        if hit is None:
            if self._last_sel_spans:
                spans = self._last_sel_spans
            else:
                return
        else:
            p1, c1 = hit
            if p0 == p1 and c0 == c1 and self._last_sel_range is None and not self._last_sel_spans:
                return
            spans = compute_selection_spans(p0, c0, p1, c1, self._page_raw_char_count)
            if len(spans) == 1 and spans[0][1] == spans[0][2]:
                self._clear_selection()
                return

        if not spans:
            self._clear_selection()
            return
        self._last_sel_spans = spans
        self._highlight_selection_spans(spans)
        self.selected_text = self._extract_text_for_spans(spans)
        if self.selected_text:
            word_count = len(self.selected_text.split())
            page_note = f" ({len(spans)} sayfa)" if len(spans) > 1 else ""
            self.status_label.configure(
                text=f"✓ {word_count} kelime{page_note} seçildi (Kopyala: Ctrl+C • Çevir: Ctrl+T)."
            )
            self._show_selection_toolbar_for_spans(spans)
            if self.translation_config.should_auto_translate():
                self.translate_current_selection()

    def _on_double_click(self, event):
        if self.interaction_mode != "select":
            return
        cx = self.canvas.canvasx(event.x)
        cy = self.canvas.canvasy(event.y)
        p_idx = self._find_page_at(cx, cy)
        if p_idx is None:
            return
        p_entry = self._rendered_pages[p_idx]

        hit_ft = self._find_freetext_at(p_entry, cx, cy)
        if hit_ft is not None:
            self._clear_selection()
            self._open_freetext_editor(p_entry, cx, cy, event.x_root, event.y_root, existing_ft=hit_ft)
            return

        c_idx = find_nearest_char(p_entry, cx, cy)
        if c_idx is None:
            return

        lo, hi = find_word_bounds(p_entry["chars"], c_idx)
        self._last_sel_spans = [(p_entry["page_idx"], lo, hi)]
        self._highlight_char_range(p_idx, lo, hi)
        self.selected_text = extract_selected_string(p_entry["chars"], lo, hi)
        if self.selected_text:
            self.status_label.configure(text=f"✓ Seçildi: {self.selected_text} (Kopyala: Ctrl+C • Çevir: Ctrl+T)")
            self._show_selection_toolbar(p_idx, lo, hi)
            if self.translation_config.should_auto_translate():
                self.translate_current_selection()

    def _close_selection_toolbar(self):
        if self._selection_toolbar is not None:
            try:
                self._selection_toolbar.destroy()
            except Exception:
                pass
            self._selection_toolbar = None

    def _show_selection_toolbar(self, p_idx: int, lo: int, hi: int):
        if p_idx >= len(self._rendered_pages):
            return
        p_entry = self._rendered_pages[p_idx]
        self._last_sel_spans = [(p_entry["page_idx"], lo, hi)]
        self._show_selection_toolbar_for_spans(self._last_sel_spans)

    def _show_selection_toolbar_for_spans(self, spans: list[tuple[int, int, int]]):
        self._close_selection_toolbar()
        if not spans:
            return
        p0, lo0, hi0 = spans[0]
        self._last_sel_spans = list(spans)
        self._last_sel_page_and_range = (p0, lo0, hi0)

        p_entry = self._get_rendered_page_by_id(p0)
        if p_entry is None:
            p_entry = self._get_rendered_page_by_id(spans[-1][0])
            if p_entry is None:
                return
            _, lo0, hi0 = spans[-1]
        sx0, sy0, sx1, sy1 = self._get_selection_screen_box(p_entry, lo0, hi0)

        self._selection_toolbar = SelectionToolbarPopup(
            self,
            sel_x0=sx0,
            sel_y0=sy0,
            sel_x1=sx1,
            sel_y1=sy1,
            on_copy=self._copy_and_dismiss_sel_bar,
            on_markup=self._apply_selection_markup,
            on_sticky=self._create_sticky_at_selection,
            on_translate=self.translate_current_selection,
            translate_icon=self.icons["translate"],
            on_toggle_auto=self._toggle_auto_translate,
            auto_enabled=bool(self.translation_config.data.get("auto_translate", False)),
            on_edit_text=self.open_inline_text_editor_for_selection,
        )

    def _toggle_auto_translate(self) -> bool:
        cur = bool(self.translation_config.data.get("auto_translate", True))
        new_val = not cur
        self.translation_config.data["auto_translate"] = new_val
        self.translation_config.save()
        msg = "✓ Otomatik çeviri açıldı." if new_val else "Otomatik çeviri kapatıldı (Çevir butonu veya Ctrl+T ile kullanabilirsiniz)."
        self.status_label.configure(text=msg)
        return new_val

    def _copy_and_dismiss_sel_bar(self):
        self._copy_selected_text()
        self._close_selection_toolbar()
