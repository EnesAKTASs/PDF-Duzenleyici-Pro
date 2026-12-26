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

    @staticmethod
    def _find_stamp_at(p_entry: dict, cx: float, cy: float) -> dict | None:
        for st in reversed(p_entry.get("stamp_annots", ())):
            ax0, ay0, ax1, ay1 = st["rect"]
            if (ax0 - 6) <= cx <= (ax1 + 6) and (ay0 - 6) <= cy <= (ay1 + 6):
                return st
        return None

    @staticmethod
    def _hit_corner_resize(rect: tuple[float, float, float, float], cx: float, cy: float, tol: float = 11.0) -> bool:
        _, _, ax1, ay1 = rect
        return abs(cx - ax1) <= tol and abs(cy - ay1) <= tol

    @staticmethod
    def _find_widget_at(p_entry: dict, cx: float, cy: float) -> dict | None:
        for wf in p_entry.get("widget_fields", ()):
            if wf.get("readonly"):
                continue
            wx0, wy0, wx1, wy1 = wf["rect"]
            if (wx0 - 2.0) <= cx <= (wx1 + 2.0) and (wy0 - 2.0) <= cy <= (wy1 + 2.0):
                return wf
        return None

    def _on_canvas_hover(self, event):
        if self._active_measure is not None and self.interaction_mode == "measure":
            cx = self.canvas.canvasx(event.x)
            cy = self.canvas.canvasy(event.y)
            self._on_measure_drag_or_move(cx, cy)
            return
        if (
            self._active_stroke is not None
            or self._active_shape is not None
            or self._active_crop_box is not None
            or self._erasing_drag
            or self._drag_annot is not None
            or self._is_panning
        ):
            return
        cx = self.canvas.canvasx(event.x)
        cy = self.canvas.canvasy(event.y)
        p_idx = self._find_page_at(cx, cy)

        hovered_xref = None
        hover_rect = None
        hover_color = "#3B82F6"
        hover_is_ft = False
        hover_is_stamp = False
        hover_is_widget = False
        hovered_link = None
        if self._space_pan_down:
            new_cursor = "fleur"
        elif self.interaction_mode == "pen":
            new_cursor = "circle" if self.pen_eraser_mode else "pencil"
        elif self.interaction_mode == "shape":
            new_cursor = "circle" if self.pen_eraser_mode else "tcross"
        elif self.interaction_mode in ("freetext", "stamp_place"):
            new_cursor = "tcross"
        elif self.interaction_mode in ("snapshot", "redact", "table_crop", "handwriting_crop", "measure"):
            new_cursor = "crosshair"
        elif self.interaction_mode == "form":
            new_cursor = "hand2"
        elif self.interaction_mode == "sticky":
            new_cursor = "plus"
        else:
            new_cursor = "xterm"

        if not self._space_pan_down and p_idx is not None:
            p_entry = self._rendered_pages[p_idx]
            if self.interaction_mode in ("pen", "shape"):
                if self.pen_eraser_mode:
                    hit_ink = find_ink_at(p_entry, cx, cy) or self._find_stamp_at(p_entry, cx, cy)
                    if hit_ink is not None:
                        hovered_xref = hit_ink["xref"]
                        hover_rect = hit_ink["rect"]
                        hover_color = "#DC2626"
                        new_cursor = "hand2"
            elif self.interaction_mode == "form":
                hit_wf = self._find_widget_at(p_entry, cx, cy)
                if hit_wf is not None:
                    hovered_xref = hit_wf["xref"]
                    hover_rect = hit_wf["rect"]
                    hover_color = "#4F46E5"
                    hover_is_widget = True
                    new_cursor = "hand2"
            elif self.interaction_mode not in ("edit_text", "snapshot", "redact", "table_crop", "handwriting_crop", "measure", "stamp_place"):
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
                        if self._hit_corner_resize(hit_ft["rect"], cx, cy):
                            new_cursor = "size_nw_se"
                        else:
                            new_cursor = "fleur" if self._hit_freetext_border(hit_ft["rect"], cx, cy) else "hand2"
                    else:
                        hit_sp = self._find_stamp_at(p_entry, cx, cy)
                        if hit_sp is not None:
                            hovered_xref = hit_sp["xref"]
                            hover_rect = hit_sp["rect"]
                            hover_color = "#0891B2"
                            hover_is_stamp = True
                            new_cursor = "size_nw_se" if self._hit_corner_resize(hit_sp["rect"], cx, cy) else "fleur"
                        elif self.interaction_mode == "select":
                            hit_wf = self._find_widget_at(p_entry, cx, cy)
                            if hit_wf is not None:
                                hovered_xref = hit_wf["xref"]
                                hover_rect = hit_wf["rect"]
                                hover_color = "#4F46E5"
                                hover_is_widget = True
                                new_cursor = "hand2"
                            else:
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
                show_handles = hover_is_ft or hover_is_stamp
                self.canvas.create_rectangle(
                    hx0 - 4,
                    hy0 - 4,
                    hx1 + 4,
                    hy1 + 4,
                    outline=hover_color,
                    width=1.8 if (show_handles or hover_is_widget) else 1.5,
                    dash=(5, 3) if show_handles else (4, 3),
                    tags="annot_hover",
                )
                if show_handles:
                    for kx, ky in ((hx0 - 4, hy0 - 4), (hx1 + 4, hy0 - 4), (hx0 - 4, hy1 + 4)):
                        self.canvas.create_rectangle(
                            kx - 3, ky - 3, kx + 3, ky + 3,
                            fill="#FFFFFF", outline=hover_color, width=1.5, tags="annot_hover",
                        )
                    # Sağ-alt köşe: etkileşimli yeniden boyutlandırma tutamacı
                    self.canvas.create_rectangle(
                        hx1 - 2, hy1 - 2, hx1 + 8, hy1 + 8,
                        fill=hover_color, outline="#FFFFFF", width=1.5, tags="annot_hover",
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
        elif self.interaction_mode in ("freetext", "stamp_place"):
            self._set_canvas_cursor("tcross")
        elif self.interaction_mode in ("snapshot", "redact", "table_crop", "handwriting_crop", "measure"):
            self._set_canvas_cursor("crosshair")
        elif self.interaction_mode == "form":
            self._set_canvas_cursor("hand2")
        elif self.interaction_mode == "sticky":
            self._set_canvas_cursor("plus")
        else:
            self._set_canvas_cursor("xterm")

    def _find_nearest_page_for_crop(self, cx: float, cy: float, max_pad: float = 32.0) -> int | None:
        exact = self._find_page_at(cx, cy)
        if exact is not None:
            return exact
        best_i = None
        best_d2 = max_pad * max_pad
        for i, p in enumerate(self._rendered_pages):
            dx = max(p["x"] - cx, 0.0, cx - (p["x"] + p["w"]))
            dy = max(p["y"] - cy, 0.0, cy - (p["y"] + p["h"]))
            d2 = dx * dx + dy * dy
            if d2 <= best_d2:
                best_d2 = d2
                best_i = i
        return best_i

    def _on_canvas_left_down(self, event):
        if self._space_pan_down:
            self._on_pan_start(event)
            return

        cx = self.canvas.canvasx(event.x)
        cy = self.canvas.canvasy(event.y)
        p_idx = self._find_page_at(cx, cy)
        if p_idx is None and self.interaction_mode in ("snapshot", "redact", "table_crop", "handwriting_crop"):
            p_idx = self._find_nearest_page_for_crop(cx, cy)

        if p_idx is None:
            self._clear_selection()
            self._close_sticky_popup()
            self._close_freetext_editor()
            self._close_widget_editor()
            return

        p_entry = self._rendered_pages[p_idx]

        if self.interaction_mode == "stamp_place":
            self._close_sticky_popup()
            self._close_freetext_editor()
            self._close_widget_editor()
            self._close_selection_toolbar()
            self._place_pending_stamp_at(p_entry, cx, cy)
            return

        if self.interaction_mode in ("snapshot", "redact", "table_crop", "handwriting_crop"):
            self._close_sticky_popup()
            self._close_freetext_editor()
            self._close_widget_editor()
            self._close_selection_toolbar()
            self._start_crop_box(self.interaction_mode, p_entry, cx, cy)
            return

        if self.interaction_mode == "measure":
            self._close_sticky_popup()
            self._close_freetext_editor()
            self._close_widget_editor()
            self._close_selection_toolbar()
            self._on_measure_click(p_entry, cx, cy)
            return

        if self.interaction_mode == "form":
            self._close_sticky_popup()
            self._close_freetext_editor()
            self._close_selection_toolbar()
            hit_wf = self._find_widget_at(p_entry, cx, cy)
            if hit_wf is not None:
                self._activate_widget(p_entry, hit_wf, event)
            else:
                self._close_widget_editor()
            return

        if self.interaction_mode == "pen":
            self._close_sticky_popup()
            self._close_freetext_editor()
            self._close_widget_editor()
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
            self._close_widget_editor()
            self._close_selection_toolbar()
            if self.pen_eraser_mode:
                self._erasing_drag = True
                self._erase_ink_at(p_entry, cx, cy)
            else:
                self._start_shape_draw(p_entry, cx, cy)
            return

        if self.interaction_mode == "sticky":
            self._close_widget_editor()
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
            self._close_widget_editor()
            self._close_inline_text_editor()
            self._handle_edit_text_click(p_idx, p_entry, cx, cy)
            return

        if self.interaction_mode == "freetext":
            self._close_widget_editor()
            hit_sticky = self._find_sticky_at(p_entry, cx, cy)
            if hit_sticky is not None:
                self._close_freetext_editor()
                self._toggle_sticky_bubble(p_entry["page_idx"], hit_sticky, event.x_root, event.y_root)
                return
            self._close_sticky_popup()
            hit_ft = self._find_freetext_at(p_entry, cx, cy)
            if hit_ft is not None:
                ax0, ay0, ax1, ay1 = hit_ft["rect"]
                is_resz = self._hit_corner_resize(hit_ft["rect"], cx, cy)
                self._drag_annot = {
                    "kind": "freetext",
                    "action": "resize" if is_resz else "move",
                    "page_idx": p_entry["page_idx"],
                    "annot": hit_ft,
                    "orig_rect": (ax0, ay0, ax1, ay1),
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

        # Metin Seç modunda: Yapışkan Not, Metin Kutusu, Damga/İmza veya Form alanı etkileşimi
        self._close_widget_editor()
        hit_sticky = self._find_sticky_at(p_entry, cx, cy)
        if hit_sticky is not None:
            self._clear_selection()
            self._close_freetext_editor()
            self._selected_stamp_ref = None
            ax0, ay0, ax1, ay1 = hit_sticky["rect"]
            self._drag_annot = {
                "kind": "sticky",
                "action": "move",
                "page_idx": p_entry["page_idx"],
                "annot": hit_sticky,
                "orig_rect": (ax0, ay0, ax1, ay1),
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
            self._selected_stamp_ref = None
            ax0, ay0, ax1, ay1 = hit_ft["rect"]
            is_resz = self._hit_corner_resize(hit_ft["rect"], cx, cy)
            self._drag_annot = {
                "kind": "freetext",
                "action": "resize" if is_resz else "move",
                "page_idx": p_entry["page_idx"],
                "annot": hit_ft,
                "orig_rect": (ax0, ay0, ax1, ay1),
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

        hit_sp = self._find_stamp_at(p_entry, cx, cy)
        if hit_sp is not None:
            self._clear_selection()
            self._close_sticky_popup()
            self._close_freetext_editor()
            ax0, ay0, ax1, ay1 = hit_sp["rect"]
            is_resz = self._hit_corner_resize(hit_sp["rect"], cx, cy)
            self._selected_stamp_ref = (p_entry["page_idx"], hit_sp["xref"])
            self._drag_annot = {
                "kind": "stamp",
                "action": "resize" if is_resz else "move",
                "page_idx": p_entry["page_idx"],
                "annot": hit_sp,
                "orig_rect": (ax0, ay0, ax1, ay1),
                "start_cx": cx,
                "start_cy": cy,
                "offset_x": cx - ax0,
                "offset_y": cy - ay0,
                "w": max(20.0, ax1 - ax0),
                "h": max(14.0, ay1 - ay0),
                "root_x": event.x_root,
                "root_y": event.y_root,
                "moved": False,
            }
            return

        hit_wf = self._find_widget_at(p_entry, cx, cy)
        if hit_wf is not None:
            self._clear_selection()
            self._close_sticky_popup()
            self._close_freetext_editor()
            self._selected_stamp_ref = None
            self._activate_widget(p_entry, hit_wf, event)
            return

        self._selected_stamp_ref = None
        self._close_sticky_popup()
        self._close_freetext_editor()

        # Shift+Tık: Mevcut seçim çapasından tıklanan sayfaya/karaktere sayfalar arası seçimi genişlet
        if bool(getattr(event, "state", 0) & 0x0001) and getattr(self, "_sel_anchor", None) is not None and self.doc is not None:
            anchor_p, anchor_c = self._sel_anchor
            if 0 <= anchor_p < self.total_pages:
                hit = self._find_drag_target_char(cx, cy)
                if hit is not None:
                    spans = compute_selection_spans(anchor_p, anchor_c, hit[0], hit[1], self._page_raw_char_count)
                    if spans:
                        self._press_pos = None
                        self._sel_start_info = None
                        self._last_sel_spans = spans
                        self._last_sel_page_and_range = spans[0]
                        p_list_idx = next(
                            (i for i, pe in enumerate(self._rendered_pages) if pe["page_idx"] == spans[0][0]),
                            None,
                        )
                        if p_list_idx is not None:
                            self._last_sel_range = (p_list_idx, spans[0][1], spans[0][2])
                        self._highlight_selection_spans(spans)
                        self.selected_text = self._extract_text_for_spans(spans)
                        if self.selected_text:
                            word_count = len(self.selected_text.split())
                            page_note = f" ({len(spans)} sayfa)" if len(spans) > 1 else ""
                            self.status_label.configure(
                                text=f"✓ {word_count} kelime{page_note} seçildi (Kopyala: Ctrl+C • Çevir: Ctrl+T)."
                            )
                            self._show_selection_toolbar_for_spans(spans)
                        return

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
                a_len = max(6.0, px_w * 2.1 + 3.0)
                a_wing = max(7.0, px_w * 2.3 + 3.2)
                a_hw = max(2.6, px_w * 0.9 + 1.3)
                kw["arrowshape"] = (a_len, a_wing, a_hw)
            elif kind == "arrow_double":
                kw["arrow"] = tk.BOTH
                a_len = max(5.5, px_w * 1.9 + 2.8)
                a_wing = max(6.5, px_w * 2.1 + 3.0)
                a_hw = max(2.5, px_w * 0.85 + 1.2)
                kw["arrowshape"] = (a_len, a_wing, a_hw)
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
        hit_ink = find_ink_at(p_entry, cx, cy) or self._find_stamp_at(p_entry, cx, cy)
        if hit_ink is None or self.doc is None:
            return False
        xref = hit_ink["xref"]
        page_idx = p_entry["page_idx"]
        try:
            before = self._capture_pages_for_history([page_idx], include_contents=False)
            delete_annot_by_xref(self.doc, page_idx, xref)
            after = self._capture_pages_for_history([page_idx], include_contents=False)
            self._cmd_history.record("Çizim / damga silme", before, after)
            self._ink_undo_stack = [item for item in self._ink_undo_stack if item != (page_idx, xref)]
            if self._selected_stamp_ref == (page_idx, xref):
                self._selected_stamp_ref = None
            self._invalidate_page_cache(page_idx)
            self._mark_unsaved(True)
            self._refresh_single_rendered_page(page_idx)
            self._refresh_right_panel_tabs()
            self.status_label.configure(text="✓ Çizim / damga silindi (Ctrl+Z ile geri alınabilir).")
            return True
        except Exception:
            return False

    # ======================== 8c. v3.1 FORM, İMZA, DAMGA, SNAPSHOT & SANSÜR ========================
    def _close_widget_editor(self):
        if getattr(self, "_widget_popup", None) is not None:
            try:
                self._widget_popup.destroy()
            except Exception:
                pass
            self._widget_popup = None

    def _close_snapshot_toast(self):
        if getattr(self, "_snapshot_toast", None) is not None:
            try:
                self._snapshot_toast.destroy()
            except Exception:
                pass
            self._snapshot_toast = None

    def open_signature_dialog(self):
        if self.doc is None:
            messagebox.showinfo("Bilgi", "Önce bir PDF belgesi açın.")
            return

        def _on_pick(rgba_im: Image.Image, lbl: str):
            self._pending_stamp_payload = {"rgba": rgba_im, "kind": "signature", "label": lbl or "İmza"}
            self.set_interaction_mode("stamp_place")

        SignaturePadDialog(self, self._signature_store, on_select_rgba=_on_pick)

    def open_stamp_dialog(self):
        if self.doc is None:
            messagebox.showinfo("Bilgi", "Önce bir PDF belgesi açın.")
            return

        def _on_pick(rgba_im: Image.Image, lbl: str):
            self._pending_stamp_payload = {"rgba": rgba_im, "kind": "stamp", "label": lbl or "Damga"}
            self.set_interaction_mode("stamp_place")

        StampPickerDialog(self, on_select_rgba=_on_pick)

    def insert_image_stamp_dialog(self):
        if self.doc is None:
            messagebox.showinfo("Bilgi", "Önce bir PDF belgesi açın.")
            return
        path = filedialog.askopenfilename(
            title="PDF Sayfasına Eklenecek Görsel / Logo Seçin",
            filetypes=[("Görseller", "*.png *.jpg *.jpeg *.bmp *.webp")],
        )
        if not path:
            return
        try:
            with Image.open(path) as im:
                rgba = im.convert("RGBA")
            self._pending_stamp_payload = {
                "rgba": rgba,
                "kind": "image",
                "label": os.path.basename(path),
            }
            self.set_interaction_mode("stamp_place")
        except Exception as err:
            messagebox.showerror("Görsel Yükleme Hatası", f"Görsel açılamadı:\n{err}")

    def _place_pending_stamp_at(self, p_entry: dict, cx: float, cy: float):
        payload = self._pending_stamp_payload
        if self.doc is None or not payload:
            self.set_interaction_mode("select")
            return
        rgba: Image.Image = payload["rgba"]
        kind: str = payload.get("kind", "signature")
        label: str = payload.get("label", "İmza / Damga")
        page_idx = p_entry["page_idx"]

        # İmzayı veya görseli tıklanan noktanın merkezine orantılı PDF punto boyutunda yerleştir
        dpt = pymupdf.Point(cx - p_entry["x"], cy - p_entry["y"]) * p_entry["inv_pix_mat"]
        aspect = max(0.2, float(rgba.width) / max(1.0, float(rgba.height)))
        if kind == "image":
            target_w = 180.0
        elif kind == "stamp":
            target_w = 156.0
        else:
            target_w = 150.0
        target_h = max(24.0, min(220.0, target_w / aspect))
        if target_h > 140.0 and kind != "image":
            target_h = 140.0
            target_w = max(36.0, target_h * aspect)

        disp_rect = pymupdf.Rect(
            float(dpt.x) - target_w * 0.5,
            float(dpt.y) - target_h * 0.5,
            float(dpt.x) + target_w * 0.5,
            float(dpt.y) + target_h * 0.5,
        )
        try:
            before = self._capture_pages_for_history([page_idx], include_contents=False)
            new_xref = create_image_stamp_annot(self.doc, page_idx, disp_rect, rgba, kind=kind, label=label)
            after = self._capture_pages_for_history([page_idx], include_contents=False)
            self._cmd_history.record(f"{label} ekleme", before, after)
            self._selected_stamp_ref = (page_idx, new_xref)
            self._pending_stamp_payload = None
            self._commit_page_edit(page_idx)
            self.set_interaction_mode("select")
            self.status_label.configure(
                text=f"✓ {label} eklendi (Sürükleyip taşıyabilir, sağ-alt köşeden boyutlandırabilir, Ctrl+Z ile geri alabilirsiniz)."
            )
        except Exception as err:
            messagebox.showerror("Yerleştirme Hatası", f"Belgeye eklenemedi:\n{err}")

    def delete_selected_stamp(self):
        if self.doc is None or self._selected_stamp_ref is None:
            return
        page_idx, xref = self._selected_stamp_ref
        if not (0 <= page_idx < self.total_pages):
            self._selected_stamp_ref = None
            return
        try:
            before = self._capture_pages_for_history([page_idx], include_contents=False)
            delete_annot_by_xref(self.doc, page_idx, xref)
            after = self._capture_pages_for_history([page_idx], include_contents=False)
            self._cmd_history.record("İmza / Damga silme", before, after)
            self._selected_stamp_ref = None
            self.canvas.delete("annot_hover")
            self._last_hover_xref = None
            self._commit_page_edit(page_idx)
            self.status_label.configure(text="✓ Seçili imza/damga silindi (Ctrl+Z ile geri alınabilir).")
        except Exception:
            self._selected_stamp_ref = None

    def _activate_widget(self, p_entry: dict, wf: dict, event=None):
        if self.doc is None:
            return
        page_idx = p_entry["page_idx"]
        kind = wf["kind"]
        xref = wf["xref"]

        if kind in ("checkbox", "radio"):
            is_checked = str(wf.get("value") or "").strip().lower() not in ("", "off", "false", "0")
            next_bool = True if kind == "radio" else (not is_checked)
            before = self._capture_pages_for_history([page_idx], include_contents=False)
            ok, new_v = apply_widget_value(self.doc, page_idx, xref, next_bool)
            if ok:
                after = self._capture_pages_for_history([page_idx], include_contents=False)
                self._cmd_history.record("Form seçimi", before, after)
                self._commit_page_edit(page_idx)
                self.status_label.configure(text=f"✓ Form alanı güncellendi ({wf.get('label') or 'Onay'}: {new_v}).")
            return

        if kind in ("text", "combobox", "listbox"):
            self._close_widget_editor()
            wx0, wy0, _wx1, wy1 = wf["rect"]
            vx0 = self.canvas.canvasx(0)
            vy0 = self.canvas.canvasy(0)
            anchor_x = int(self.canvas.winfo_x() + (wx0 - vx0))
            anchor_y = int(self.canvas.winfo_y() + (wy1 - vy0) + 6)
            if event is not None:
                anchor_x = int(event.x_root - self.winfo_rootx())
                anchor_y = int(event.y_root - self.winfo_rooty() + 14)

            def _commit(val_str: str):
                before = self._capture_pages_for_history([page_idx], include_contents=False)
                ok, _ = apply_widget_value(self.doc, page_idx, xref, val_str)
                self._close_widget_editor()
                if ok:
                    after = self._capture_pages_for_history([page_idx], include_contents=False)
                    self._cmd_history.record("Form alanı düzenleme", before, after)
                    self._commit_page_edit(page_idx)
                    self.status_label.configure(text=f"✓ Form alanı güncellendi: {wf.get('name') or 'Alan'}")

            self._widget_popup = InlineWidgetEditorPopup(
                self,
                widget_info=wf,
                anchor_x=anchor_x,
                anchor_y=anchor_y,
                on_commit=_commit,
                on_close=self._close_widget_editor,
            )

    def _start_crop_box(self, mode: str, p_entry: dict, cx: float, cy: float):
        self.canvas.delete("active_crop_preview")
        px = max(p_entry["x"], min(cx, p_entry["x"] + p_entry["w"]))
        py = max(p_entry["y"], min(cy, p_entry["y"] + p_entry["h"]))
        self._active_crop_box = {
            "mode": mode,
            "page_idx": p_entry["page_idx"],
            "x0": px,
            "y0": py,
            "x1": px,
            "y1": py,
        }

    def _continue_crop_box(self, cx: float, cy: float):
        box = self._active_crop_box
        if box is None:
            return
        p_entry = self._get_rendered_page_by_id(box["page_idx"])
        if p_entry is None:
            return
        px = max(p_entry["x"], min(cx, p_entry["x"] + p_entry["w"]))
        py = max(p_entry["y"], min(cy, p_entry["y"] + p_entry["h"]))
        box["x1"] = px
        box["y1"] = py
        self.canvas.delete("active_crop_preview")
        rx0, ry0 = min(box["x0"], px), min(box["y0"], py)
        rx1, ry1 = max(box["x0"], px), max(box["y0"], py)
        is_red = box["mode"] == "redact"
        is_tbl = box["mode"] == "table_crop"
        is_hw = box["mode"] == "handwriting_crop"
        outline_col = "#DC2626" if is_red else ("#15803D" if is_tbl else ("#6D28D9" if is_hw else "#D97706"))
        fill_col = "#111827" if is_red else ("#DCFCE7" if is_tbl else ("#EDE9FE" if is_hw else "#FEF3C7"))
        self.canvas.create_rectangle(
            rx0, ry0, rx1, ry1,
            outline=outline_col,
            width=2.2,
            dash=(5, 3) if not is_red else None,
            fill=fill_col,
            stipple="gray25",
            tags="active_crop_preview",
        )

    def _finish_crop_box(self, skip_confirm: bool = False):
        box = self._active_crop_box
        self._active_crop_box = None
        self.canvas.delete("active_crop_preview")
        if box is None or self.doc is None:
            return
        rx0, ry0 = min(box["x0"], box["x1"]), min(box["y0"], box["y1"])
        rx1, ry1 = max(box["x0"], box["x1"]), max(box["y0"], box["y1"])
        if (rx1 - rx0) < 8.0 or (ry1 - ry0) < 8.0:
            if box["mode"] in ("table_crop", "handwriting_crop", "snapshot", "redact"):
                self.status_label.configure(text="İpucu: Alan seçmek için sol tuşla sürükleyip dikdörtgen çizin (ESC ile iptal).")
            return
        p_entry = self._get_rendered_page_by_id(box["page_idx"])
        if p_entry is None:
            return

        if box["mode"] == "table_crop":
            try:
                inv_mat = p_entry["inv_pix_mat"]
                ox, oy = p_entry["x"], p_entry["y"]
                p_tl = pymupdf.Point(rx0 - ox, ry0 - oy) * inv_mat
                p_br = pymupdf.Point(rx1 - ox, ry1 - oy) * inv_mat
                disp_r = pymupdf.Rect(min(p_tl.x, p_br.x), min(p_tl.y, p_br.y), max(p_tl.x, p_br.x), max(p_tl.y, p_br.y))
                pg_idx = p_entry["page_idx"]
                diag: dict = {}
                pg = self.doc[pg_idx]
                try:
                    found = extract_tables_from_page(
                        pg, page_idx=pg_idx, clip_disp_rect=disp_r, allow_raster_fallback=False, diagnostics=diag,
                    )
                    region_img = None if found else render_region_for_table_ocr(pg, disp_r)
                finally:
                    del pg
                self.set_interaction_mode("select")
                if found:
                    self.open_table_export_dialog(initial_tables=found, skip_auto_scan=True, diag_info=diag)
                elif region_img is not None:
                    req_gen = getattr(self, "_table_crop_gen", 0) + 1
                    self._table_crop_gen = req_gen
                    req_doc_id = id(self.doc)
                    req_doc_path = self.doc_path
                    self.status_label.configure(text="⏳ Görsel tablo analiz ediliyor (AI Vision / Piksel-OCR)...")
                    self._ui_dispatcher.begin_work()

                    def _raster_worker(
                        im=region_img,
                        p_i=pg_idx,
                        b_t=tuple(disp_r),
                        dp=req_doc_path,
                        did=req_doc_id,
                        rgen=req_gen,
                    ):
                        w_diag: dict = {}
                        try:
                            tbls = extract_tables_from_region_image(
                                im, page_idx=p_i, bbox=b_t, diagnostics=w_diag,
                            )
                        except Exception as w_exc:
                            tbls = []
                            w_diag["ai_error"] = str(w_exc)
                        finally:
                            self._ui_dispatcher.post(self._on_raster_table_extracted, tbls, dp, did, rgen, w_diag)
                            self._ui_dispatcher.post(self._ui_dispatcher.end_work)

                    threading.Thread(target=_raster_worker, daemon=True).start()
                else:
                    self.open_table_export_dialog(initial_tables=[], skip_auto_scan=True, diag_info=diag)
            except Exception as err:
                messagebox.showerror("Tablo Çıkarma Hatası", f"Seçilen alandan tablo okunamadı:\n{err}")
            return

        if box["mode"] == "handwriting_crop":
            try:
                inv_mat = p_entry["inv_pix_mat"]
                ox, oy = p_entry["x"], p_entry["y"]
                p_tl = pymupdf.Point(rx0 - ox, ry0 - oy) * inv_mat
                p_br = pymupdf.Point(rx1 - ox, ry1 - oy) * inv_mat
                disp_rect = (
                    min(p_tl.x, p_br.x),
                    min(p_tl.y, p_br.y),
                    max(p_tl.x, p_br.x),
                    max(p_tl.y, p_br.y),
                )
                pg_idx = p_entry["page_idx"]
                hw_im = capture_page_snapshot_pil(self.doc, p_entry, rx0, ry0, rx1, ry1, dpi=240)
                self.set_interaction_mode("select")
                self.open_handwriting_ocr_dialog(
                    region_pil=hw_im,
                    page_idx=pg_idx,
                    disp_rect=disp_rect,
                    auto_start=True,
                )
            except Exception as err:
                messagebox.showerror("El Yazısı OCR Hatası", f"Seçilen el yazısı bölgesi yakalanamadı:\n{err}")
            return

        if box["mode"] == "snapshot":
            try:
                snap_im = capture_page_snapshot_pil(self.doc, p_entry, rx0, ry0, rx1, ry1, dpi=300)
                clip_ok = copy_pil_image_to_clipboard(snap_im)
                self._show_snapshot_toast(snap_im, clip_ok)
                self.set_interaction_mode("select")
                self.status_label.configure(
                    text=(
                        f"✓ Bölge (300 DPI, {snap_im.width}×{snap_im.height} px) Windows panosuna kopyalandı."
                        if clip_ok
                        else f"✓ Bölge (300 DPI, {snap_im.width}×{snap_im.height} px) yakalandı."
                    )
                )
            except Exception as err:
                messagebox.showerror("Snapshot Hatası", f"Bölge görüntüsü yakalanamadı:\n{err}")
            return

        # Gerçek Kalıcı Sansürleme (Redaction)
        page_idx = p_entry["page_idx"]
        if not skip_confirm:
            ok = messagebox.askyesno(
                "Kalıcı Sansürleme Onayı",
                f"Sayfa {page_idx + 1} üzerinde seçilen bölgenin altındaki tüm metin, çizgi ve görsel pikselleri kalıcı olarak sansürlenecektir.\n\nUygulansın mı?",
            )
            if not ok:
                return
        self._apply_canvas_redaction(p_entry, rx0, ry0, rx1, ry1)

    def _apply_canvas_redaction(self, p_entry: dict, rx0: float, ry0: float, rx1: float, ry1: float):
        page_idx = p_entry["page_idx"]
        inv_mat = p_entry["inv_pix_mat"]
        ox, oy = p_entry["x"], p_entry["y"]
        p_tl = pymupdf.Point(rx0 - ox, ry0 - oy) * inv_mat
        p_br = pymupdf.Point(rx1 - ox, ry1 - oy) * inv_mat
        pg = self.doc[page_idx]
        derot = pg.derotation_matrix
        del pg
        raw_rect = pymupdf.Rect(min(p_tl.x, p_br.x), min(p_tl.y, p_br.y), max(p_tl.x, p_br.x), max(p_tl.y, p_br.y)) * derot
        before = self._capture_pages_for_history([page_idx], include_contents=True)
        cnt = redact_pdf_regions(self.doc, page_idx, [raw_rect], fill_rgb=(0.0, 0.0, 0.0))
        if cnt > 0:
            after = self._capture_pages_for_history([page_idx], include_contents=True)
            self._cmd_history.record("Kalıcı sansürleme", before, after, clear_text=True)
            self._requires_full_rewrite = True
            self._commit_page_edit(page_idx, clear_text=True)
            self.set_interaction_mode("select")
            self.status_label.configure(
                text="✓ Bölge kalıcı olarak sansürlendi (Ctrl+S ile kaydedin veya yanlışsa Ctrl+Z ile geri alın)."
            )

    def _show_snapshot_toast(self, snap_img: Image.Image, clipboard_ok: bool):
        self._close_snapshot_toast()

        def _save_png(im: Image.Image):
            base = os.path.splitext(os.path.basename(self.doc_path or "sayfa"))[0]
            out_p = filedialog.asksaveasfilename(
                title="Snapshot Görselini Kaydet",
                defaultextension=".png",
                initialfile=f"{base}_kesit.png",
                filetypes=[("PNG Görseli", "*.png"), ("JPEG Görseli", "*.jpg")],
            )
            if not out_p:
                return
            try:
                if out_p.lower().endswith((".jpg", ".jpeg")):
                    im.convert("RGB").save(out_p, quality=95)
                else:
                    im.save(out_p, format="PNG")
                self._close_snapshot_toast()
                self.status_label.configure(text=f"✓ Snapshot kaydedildi: {os.path.basename(out_p)}")
            except Exception as err:
                messagebox.showerror("Kayıt Hatası", f"Görsel kaydedilemedi:\n{err}")

        self._snapshot_toast = SnapshotToastPopup(
            self,
            snap_img=snap_img,
            clipboard_ok=clipboard_ok,
            on_save_png=_save_png,
            on_close=self._close_snapshot_toast,
        )

    def flatten_current_document(self, silent_confirm: bool = False):
        if self.doc is None or self.total_pages == 0:
            messagebox.showinfo("Bilgi", "Önce açık bir PDF belgesi olmalıdır.")
            return
        if not silent_confirm:
            ok = messagebox.askyesno(
                "Değiştirilemez Hale Getir (Flatten)",
                "Belgedeki tüm doldurulmuş form alanları, imzalar, damgalar, çizimler ve notlar doğrudan sayfa katmanına sabitlenecektir.\n\n"
                "Bu sayede alıcılar form kutularını veya imzaları sonradan oynatamaz. Devam etmek istiyor musunuz?",
            )
            if not ok:
                return
        self._close_sticky_popup()
        self._close_freetext_editor()
        self._close_widget_editor()
        self._close_selection_toolbar()
        flush_sticky_cache_to_doc(self.doc, self.total_pages, self._sticky_cache)

        page_indices = list(range(self.total_pages))
        acro_before = capture_catalog_acro_state(self.doc)
        before = self._capture_pages_for_history(page_indices, include_contents=True)
        annot_cnt, widget_cnt = flatten_document_annotations(self.doc)
        if annot_cnt == 0 and widget_cnt == 0:
            messagebox.showinfo("Bilgi", "Belgede sabitlenecek aktif form alanı, imza veya not bulunamadı.")
            return
        self._sticky_cache.clear()
        self._freetext_meta.clear()
        self._selected_stamp_ref = None
        acro_after = capture_catalog_acro_state(self.doc)
        after = self._capture_pages_for_history(page_indices, include_contents=True)
        self._cmd_history.record(
            f"Sabitleme (Flatten: {annot_cnt + widget_cnt} öğe)",
            before,
            after,
            clear_text=True,
            catalog_acro_before=acro_before,
            catalog_acro_after=acro_after,
        )
        for p_idx in page_indices:
            self._invalidate_page_cache(p_idx, clear_text=True)
        self._requires_full_rewrite = True
        self._mark_unsaved(True)
        self.render_view()
        self._refresh_right_panel_tabs()
        self.status_label.configure(
            text=f"✓ {annot_cnt} anotasyon ve {widget_cnt} form alanı kalıcı olarak sabitlendi (Ctrl+S ile kaydedin)."
        )

    def scrub_current_metadata(self, silent: bool = False):
        if self.doc is None:
            return
        cleared = scrub_document_metadata(self.doc)
        self._requires_full_rewrite = True
        self._mark_unsaved(True)
        msg = f"✓ {cleared} adet gizli belge metadata / XMP alanı temizlendi (Ctrl+S ile kaydedin)." if cleared else "Belgede temizlenecek gizli metadata izi bulunamadı."
        self.status_label.configure(text=msg)
        if not silent:
            messagebox.showinfo("Metadata Temizliği", msg)

    # ======================== v3.2: TABLO → EXCEL, ÜST/ALTBİLGİ & ÖLÇÜM ARAÇLARI ========================
    def start_table_crop_mode(self):
        """Ekran Kırp (Snapshot) benzeri tablo alanı seçme modunu başlatır."""
        if self.doc is None:
            messagebox.showinfo("Bilgi", "Önce tablosunu aktarmak istediğiniz PDF belgesini açın.")
            return
        self.set_interaction_mode("table_crop")

    # ======================== v3.7: AI EL YAZISI OCR → DÜZ METİN ========================
    def start_handwriting_crop_mode(self):
        """El yazısı notları AI ile düz yazıya çevirmek için alan seçme modunu başlatır (Ctrl+Shift+H)."""
        if self.doc is None:
            messagebox.showinfo("Bilgi", "Önce el yazısı notlarını okumak istediğiniz PDF belgesini açın.")
            return
        self.set_interaction_mode("handwriting_crop")

    def _hw_provide_pdf_bytes(self) -> bytes | None:
        if self.doc is None:
            return None
        if self.has_unsaved_annots or self._sticky_cache or not self.doc_path or not os.path.isfile(self.doc_path):
            self._save_active_sticky_content_if_open()
            return self.doc.tobytes(garbage=0)
        return None

    def _ensure_hw_origin_tab(self, origin_tab_id: str | None) -> bool:
        if self.doc is None:
            return False
        if origin_tab_id and origin_tab_id != self._active_tab_id:
            if origin_tab_id not in self._tabs:
                messagebox.showwarning(
                    "Sekme Kapatıldı",
                    "El yazısı OCR işleminin başlatıldığı PDF sekmesi kapatıldığı için belgeye ekleme yapılamadı.",
                )
                return False
            self.switch_tab(origin_tab_id)
        return self.doc is not None

    def _hw_insert_freetext(
        self,
        page_idx: int,
        text: str,
        anchor_disp_rect: tuple[float, float, float, float] | None,
        origin_tab_id: str | None = None,
    ):
        if not self._ensure_hw_origin_tab(origin_tab_id) or not (0 <= page_idx < self.total_pages):
            return
        try:
            before = self._capture_pages_for_history([page_idx], include_contents=False)
            insert_handwriting_freetext_on_page(
                self.doc,
                page_idx,
                text,
                anchor_disp_rect=anchor_disp_rect,
                freetext_meta=self._freetext_meta,
            )
            after = self._capture_pages_for_history([page_idx], include_contents=False)
            self._cmd_history.record("El yazısı metin kutusu", before, after)
            if page_idx != self.current_page and self.view_mode == "single":
                self.go_to_page(page_idx)
            self._commit_page_edit(page_idx)
            self.status_label.configure(
                text=f"✓ El yazısı metni Sayfa {page_idx + 1} üzerine Metin Kutusu olarak eklendi (Ctrl+Z destekli)."
            )
        except Exception as err:
            messagebox.showerror("Metin Kutusu Hatası", f"Metin kutusu sayfaya eklenemedi:\n{err}")

    def _hw_insert_sticky(
        self,
        page_idx: int,
        text: str,
        anchor_disp_rect: tuple[float, float, float, float] | None,
        origin_tab_id: str | None = None,
    ):
        if not self._ensure_hw_origin_tab(origin_tab_id) or not (0 <= page_idx < self.total_pages):
            return
        try:
            pg = self.doc[page_idx]
            pr = pg.rect
            del pg
            if anchor_disp_rect is not None:
                ar = pymupdf.Rect(anchor_disp_rect).intersect(pr)
                disp_x = min(max(18.0, float(ar.x1) + 12.0), max(18.0, float(pr.width) - 36.0))
                disp_y = min(max(18.0, float(ar.y0) + 6.0), max(18.0, float(pr.height) - 36.0))
            else:
                disp_x = max(24.0, float(pr.width) - 56.0)
                disp_y = 32.0

            note_body = f"[El Yazısı OCR]\n{text.strip()}"
            before = self._capture_pages_for_history([page_idx], include_contents=False)
            new_xref, _ = create_sticky_annot_at_pdf_point(
                self.doc,
                page_idx,
                disp_x,
                disp_y,
                self.sticky_color_key,
                content=note_body,
            )
            self._sticky_cache[new_xref] = {
                "page_idx": page_idx,
                "content": note_body,
                "theme_key": self.sticky_color_key,
            }
            after = self._capture_pages_for_history([page_idx], include_contents=False)
            self._cmd_history.record("El yazısı yapışkan notu", before, after)
            if page_idx != self.current_page and self.view_mode == "single":
                self.go_to_page(page_idx)
            self._commit_page_edit(page_idx)
            self.status_label.configure(
                text=f"✓ El yazısı metni Sayfa {page_idx + 1} üzerine Yapışkan Not olarak eklendi (Ctrl+Z destekli)."
            )
        except Exception as err:
            messagebox.showerror("Yapışkan Not Hatası", f"Yapışkan not sayfaya eklenemedi:\n{err}")

    def _hw_append_study_notes(self, text: str):
        clean = str(text or "").strip()
        if not clean:
            return
        if str(self.right_panel) not in self.paned_window.panes():
            self.toggle_right_panel()
        try:
            self.right_tabs.set("Not Defteri")
        except Exception:
            pass
        cur = self.note_box.get("1.0", "end").strip()
        sep = "\n\n" if cur else ""
        self.note_box.insert("end", f"{sep}[El Yazısı OCR - Sayfa {self.current_page + 1}]\n{clean}")
        self.status_label.configure(text="✓ El yazısı metni Sağ Çalışma Panelindeki Not Defteri'ne eklendi.")

    def _hw_embed_search_layer(
        self,
        page_text_pairs: list[tuple[int, str]],
        anchor_disp_rect: tuple[float, float, float, float] | None,
        origin_tab_id: str | None = None,
    ):
        if not self._ensure_hw_origin_tab(origin_tab_id) or not page_text_pairs:
            return
        valid_pairs = [(int(pi), str(t).strip()) for pi, t in page_text_pairs if 0 <= int(pi) < self.total_pages and str(t).strip()]
        if not valid_pairs:
            return
        target_pages = sorted({pi for pi, _t in valid_pairs})
        try:
            before = self._capture_pages_for_history(target_pages, include_contents=True)
            total_words = 0
            for pi, p_txt in valid_pairs:
                total_words += embed_handwriting_text_layer_on_page(self.doc, pi, p_txt, disp_rect=anchor_disp_rect)
            after = self._capture_pages_for_history(target_pages, include_contents=True)
            self._cmd_history.record("El yazısı aranabilir katman", before, after)
            for pi in target_pages:
                self._commit_page_edit(pi)
            self.status_label.configure(
                text=f"✓ {total_words} kelime görünmez arama katmanı olarak eklendi (Ctrl+F ile aranabilir)."
            )
        except Exception as err:
            messagebox.showerror("Metin Katmanı Hatası", f"PDF arama katmanı eklenemedi:\n{err}")

    def open_handwriting_ocr_dialog(
        self,
        *,
        region_pil: Image.Image | None = None,
        page_idx: int | None = None,
        disp_rect: tuple[float, float, float, float] | None = None,
        auto_start: bool = True,
    ):
        if self.doc is None:
            messagebox.showinfo("Bilgi", "Önce bir PDF belgesi açın.")
            return None

        if getattr(self, "_handwriting_dialog", None) is not None and self._handwriting_dialog.winfo_exists():
            try:
                self._handwriting_dialog._on_close()
            except Exception:
                pass
            self._handwriting_dialog = None

        tgt_page = self.current_page if page_idx is None else max(0, min(int(page_idx), self.total_pages - 1))
        origin_tid = self._active_tab_id
        dlg = HandwritingOcrDialog(
            self,
            pdf_path=self.doc_path,
            total_pages=self.total_pages,
            current_page_idx=tgt_page,
            display_title=os.path.basename(self.doc_path or "Belge"),
            region_pil=region_pil,
            anchor_disp_rect=disp_rect,
            source_pdf_bytes_provider=self._hw_provide_pdf_bytes,
            password=self._doc_password,
            config_mgr=self.translation_config,
            auto_start=auto_start,
            on_open_ai_settings=self.open_translation_settings,
            on_insert_freetext=lambda p, t, r, tid=origin_tid: self._hw_insert_freetext(p, t, r, origin_tab_id=tid),
            on_insert_sticky=lambda p, t, r, tid=origin_tid: self._hw_insert_sticky(p, t, r, origin_tab_id=tid),
            on_send_study_notes=self._hw_append_study_notes,
            on_embed_search_layer=lambda pairs, r, tid=origin_tid: self._hw_embed_search_layer(pairs, r, origin_tab_id=tid),
        )
        self._handwriting_dialog = dlg
        return dlg

    def _on_raster_table_extracted(
        self,
        tables: list[dict],
        req_doc_path: str | None = None,
        req_doc_id: int | None = None,
        req_gen: int | None = None,
        diag_info: dict | None = None,
    ):
        if not self.winfo_exists() or self.doc is None:
            return
        if req_gen is not None and req_gen != getattr(self, "_table_crop_gen", req_gen):
            return
        if req_doc_id is not None and req_doc_id != id(self.doc):
            return
        if req_doc_path and self.doc_path and req_doc_path != self.doc_path:
            return
        if tables:
            strat = tables[0].get("strategy", "")
            via = "AI Vision" if strat == "ai_vision" else "Piksel-OCR"
            self.status_label.configure(text=f"✓ Görsel tablo çıkarıldı ({via}: {tables[0]['row_count']}×{tables[0]['col_count']}).")
        else:
            err_hint = (diag_info or {}).get("ai_error", "")
            if err_hint:
                self.status_label.configure(text=f"⚠ Görsel tablo algılanamadı ({err_hint[:70]}).")
            else:
                self.status_label.configure(text="⚠ Seçilen görselde tablo algılanamadı.")
        self.open_table_export_dialog(initial_tables=tables, skip_auto_scan=True, diag_info=diag_info)

    def open_table_export_dialog(
        self,
        initial_tables: list[dict] | None = None,
        skip_auto_scan: bool = False,
        diag_info: dict | None = None,
    ):
        if self.doc is None:
            messagebox.showinfo("Bilgi", "Önce tablolarını aktarmak istediğiniz PDF belgesini açın.")
            return
        if skip_auto_scan:
            tables = list(initial_tables or [])
        else:
            pg_idx = max(0, min(self.current_page, self.total_pages - 1))
            pg = self.doc[pg_idx]
            try:
                tables = extract_tables_from_page(pg, page_idx=pg_idx)
            finally:
                del pg
            if not tables and 1 < self.total_pages <= 20:
                tables = extract_tables_from_document(self.doc)

        TableExportDialog(
            self,
            self.doc,
            self.doc_path or "",
            tables,
            on_start_crop_mode=lambda: self.set_interaction_mode("table_crop"),
            diag_info=diag_info,
            on_open_ai_settings=getattr(self, "open_translation_settings", None),
        )

    def open_header_footer_dialog(self):
        if self.doc is None:
            messagebox.showinfo("Bilgi", "Önce bir PDF belgesi açın.")
            return
        doc_title = (self.doc.metadata or {}).get("title") or os.path.basename(self.doc_path or "Belge.pdf")
        HeaderFooterDialog(
            self,
            total_pages=self.total_pages,
            doc_title=doc_title,
            on_apply=self.apply_header_footer_payload,
        )

    def apply_header_footer_payload(self, payload: dict) -> list[int]:
        if self.doc is None:
            return []
        try:
            rng_spec = str(payload.get("page_range") or "")
            target_pages = parse_page_range_spec(rng_spec, self.total_pages)
            if payload.get("skip_first_page") and 0 in target_pages:
                target_pages = [p for p in target_pages if p != 0]
            if not target_pages:
                raise ValueError("Belirtilen aralıkta uygulanacak sayfa bulunamadı.")
            before = self._capture_pages_for_history(target_pages, include_contents=True)
            modified = apply_header_footer(
                self.doc,
                header_left=payload.get("header_left", ""),
                header_center=payload.get("header_center", ""),
                header_right=payload.get("header_right", ""),
                footer_left=payload.get("footer_left", ""),
                footer_center=payload.get("footer_center", ""),
                footer_right=payload.get("footer_right", ""),
                start_number=int(payload.get("start_number", 1)),
                font_size=float(payload.get("font_size", 10.0)),
                color_hex=str(payload.get("color_hex") or "#334155"),
                margin_pt=float(payload.get("margin_pt", 24.0)),
                skip_first_page=bool(payload.get("skip_first_page", False)),
                page_range=rng_spec,
                doc_path=self.doc_path or "",
            )
            after = self._capture_pages_for_history(modified, include_contents=True)
            self._cmd_history.record("Üstbilgi / Altbilgi & Sayfa No", before, after, clear_text=True)
            for p_i in modified:
                self._invalidate_page_cache(p_i, clear_text=True)
            self._mark_unsaved(True)
            self.render_view()
            self.status_label.configure(
                text=f"✓ {len(modified)} sayfaya üstbilgi/altbilgi uygulandı (Ctrl+Z ile geri alınabilir)."
            )
            return modified
        except Exception as err:
            messagebox.showerror("Üstbilgi / Altbilgi Hatası", str(err))
            return []

    def start_measure_tool(self, kind: str = "distance"):
        if kind not in ("distance", "perimeter", "area"):
            kind = "distance"
        self.measure_kind = kind
        if hasattr(self, "cmb_measure_unit"):
            self.measure_unit = self.cmb_measure_unit.get() or self.measure_unit
        self.set_interaction_mode("measure")

    def _on_measure_click(self, p_entry: dict, cx: float, cy: float):
        px = max(p_entry["x"], min(cx, p_entry["x"] + p_entry["w"]))
        py = max(p_entry["y"], min(cy, p_entry["y"] + p_entry["h"]))
        dpt = pymupdf.Point(px - p_entry["x"], py - p_entry["y"]) * p_entry["inv_pix_mat"]
        pt_disp = (float(dpt.x), float(dpt.y))

        m = self._active_measure
        if m is None or m["page_idx"] != p_entry["page_idx"]:
            self._active_measure = {
                "kind": self.measure_kind,
                "page_idx": p_entry["page_idx"],
                "canvas_pts": [(px, py)],
                "disp_pts": [pt_disp],
                "hover_pt": (px, py),
                "hover_disp": pt_disp,
                "dragged": False,
            }
            self._draw_active_measure_preview()
            return

        if m["kind"] == "distance":
            m["canvas_pts"].append((px, py))
            m["disp_pts"].append(pt_disp)
            self._finish_active_measure()
            return

        lx, ly = m["canvas_pts"][-1]
        if math.hypot(px - lx, py - ly) >= 3.0:
            m["canvas_pts"].append((px, py))
            m["disp_pts"].append(pt_disp)
            m["hover_pt"] = (px, py)
            m["hover_disp"] = pt_disp
            self._draw_active_measure_preview()

    def _on_measure_drag_or_move(self, cx: float, cy: float):
        m = self._active_measure
        if m is None:
            return
        p_entry = self._get_rendered_page_by_id(m["page_idx"])
        if p_entry is None:
            return
        px = max(p_entry["x"], min(cx, p_entry["x"] + p_entry["w"]))
        py = max(p_entry["y"], min(cy, p_entry["y"] + p_entry["h"]))
        dpt = pymupdf.Point(px - p_entry["x"], py - p_entry["y"]) * p_entry["inv_pix_mat"]
        if math.hypot(px - m["canvas_pts"][0][0], py - m["canvas_pts"][0][1]) >= 8.0:
            m["dragged"] = True
        m["hover_pt"] = (px, py)
        m["hover_disp"] = (float(dpt.x), float(dpt.y))
        self._draw_active_measure_preview()

    def _compute_measure_label(self, kind: str, disp_pts: list[tuple[float, float]]) -> str:
        if kind == "distance" and len(disp_pts) >= 2:
            return compute_distance_metrics(disp_pts[0], disp_pts[1], unit=self.measure_unit, scale_ratio=self.measure_scale)["label"]
        if kind == "perimeter" and len(disp_pts) >= 2:
            return compute_polyline_perimeter(disp_pts, unit=self.measure_unit, scale_ratio=self.measure_scale)["label"]
        if kind == "area" and len(disp_pts) >= 3:
            return compute_polygon_area_and_perimeter(disp_pts, unit=self.measure_unit, scale_ratio=self.measure_scale)["label"]
        return "Ölçüm yapılıyor..."

    def _update_live_measure_readout(self) -> str:
        m = self._active_measure
        if m is None:
            return ""
        pts = list(m["disp_pts"])
        if m.get("hover_disp") is not None:
            pts.append(m["hover_disp"])
        lbl = self._compute_measure_label(m["kind"], pts)
        if hasattr(self, "lbl_measure_readout"):
            self.lbl_measure_readout.configure(text=lbl)
        return lbl

    def _draw_active_measure_preview(self):
        self.canvas.delete("active_measure_preview")
        m = self._active_measure
        if m is None:
            return
        cpts = list(m["canvas_pts"])
        if m.get("hover_pt") is not None:
            cpts.append(m["hover_pt"])
        if len(cpts) >= 2:
            flat = [coord for xy in cpts for coord in xy]
            if m["kind"] == "area" and len(cpts) >= 3:
                self.canvas.create_polygon(
                    *flat, outline="#0284C7", width=2.0, fill="#BAE6FD",
                    stipple="gray25", dash=(5, 3), tags="active_measure_preview",
                )
            else:
                self.canvas.create_line(*flat, fill="#0284C7", width=2.2, dash=(5, 3), tags="active_measure_preview")
        for vx, vy in m["canvas_pts"]:
            self.canvas.create_oval(
                vx - 3.5, vy - 3.5, vx + 3.5, vy + 3.5,
                fill="#FFFFFF", outline="#0284C7", width=2, tags="active_measure_preview",
            )
        lbl = self._update_live_measure_readout()
        if lbl and cpts:
            tx, ty = cpts[-1][0] + 12, cpts[-1][1] - 16
            self.canvas.create_rectangle(
                tx - 4, ty - 9, tx + max(65, len(lbl) * 6.5), ty + 9,
                fill="#0369A1", outline="#FFFFFF", width=1, tags="active_measure_preview",
            )
            self.canvas.create_text(
                tx, ty, anchor="w", text=lbl, fill="#FFFFFF",
                font=(FONT_FAMILY, 9, "bold"), tags="active_measure_preview",
            )

    def _finish_active_measure(self):
        m = self._active_measure
        self._active_measure = None
        self.canvas.delete("active_measure_preview")
        if m is None or self.doc is None:
            return
        kind = m["kind"]
        pts = list(m["disp_pts"])
        min_pts = 3 if kind == "area" else 2
        if len(pts) < min_pts:
            if hasattr(self, "lbl_measure_readout"):
                self.lbl_measure_readout.configure(text=f"En az {min_pts} nokta seçin.")
            return
        lbl = self._compute_measure_label(kind, pts)
        page_idx = m["page_idx"]
        before = self._capture_pages_for_history([page_idx], include_contents=False)
        create_measurement_annot(self.doc, page_idx, kind, pts, lbl)
        after = self._capture_pages_for_history([page_idx], include_contents=False)
        self._cmd_history.record(f"Ölçüm ({lbl})", before, after)
        self._commit_page_edit(page_idx)
        if hasattr(self, "lbl_measure_readout"):
            self.lbl_measure_readout.configure(text=f"✓ {lbl}")
        self.status_label.configure(text=f"✓ Ölçüm eklendi: {lbl} (Ctrl+Z ile geri alınabilir).")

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
        if not parts:
            return ""
        merged = parts[0]
        for nxt in parts[1:]:
            if re.search(r"[A-Za-zÇĞİÖŞÜçğıöşü]-\s*$", merged) and re.match(r"^\s*[a-zçğıöşü]", nxt):
                merged = re.sub(r"-\s*$", "", merged) + nxt.lstrip()
            else:
                merged = merged.rstrip() + "\n" + nxt.lstrip("\n")
        return merged.strip()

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
        if ev_y < 32:
            dist = 32.0 - ev_y
            units = -min(6, max(1, int(dist // 18) + 1))
        elif ev_y > canv_h - 32:
            dist = ev_y - (canv_h - 32.0)
            units = min(6, max(1, int(dist // 18) + 1))
        else:
            units = 0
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
        self._sel_autoscroll_job = self.after(32, self._step_sel_autoscroll)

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
            if drag.get("action") == "resize":
                ox0, oy0, _ox1, _oy1 = drag["orig_rect"]
                nx1 = max(ox0 + 24.0, cx)
                ny1 = max(oy0 + 16.0, cy)
                if bool(getattr(event, "state", 0) & 0x0001) and drag["w"] > 0 and drag["h"] > 0:
                    ny1 = oy0 + (nx1 - ox0) * (drag["h"] / drag["w"])
                drag["resize_rect"] = (ox0, oy0, nx1, ny1)
                self.canvas.create_rectangle(
                    ox0, oy0, nx1, ny1,
                    outline="#0891B2" if drag["kind"] == "stamp" else "#0284C7",
                    width=2,
                    dash=(4, 3),
                    tags="annot_drag_preview",
                )
                self.canvas.configure(cursor="size_nw_se")
            else:
                nx0 = cx - drag["offset_x"]
                ny0 = cy - drag["offset_y"]
                col = "#D97706" if drag["kind"] == "sticky" else ("#0891B2" if drag["kind"] == "stamp" else "#0284C7")
                self.canvas.create_rectangle(
                    nx0, ny0, nx0 + drag["w"], ny0 + drag["h"],
                    outline=col, width=2, dash=(4, 3), tags="annot_drag_preview",
                )
                self.canvas.configure(cursor="fleur")
            return

        if self._active_crop_box is not None and self.interaction_mode in ("snapshot", "redact", "table_crop"):
            self._continue_crop_box(cx, cy)
            return

        if self._active_measure is not None and self.interaction_mode == "measure":
            self._on_measure_drag_or_move(cx, cy)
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
                    if drag.get("action") == "resize" and "resize_rect" in drag:
                        rx0, ry0, rx1, ry1 = drag["resize_rect"]
                        resize_annot_to_canvas_rect(
                            self.doc, p_entry, drag["annot"]["xref"], rx0, ry0, rx1, ry1
                        )
                        op_lbl = "Anotasyon boyutlandırma"
                        msg_ok = "✓ Boyut güncellendi (Ctrl+Z ile geri alınabilir)."
                    else:
                        move_annot_to_canvas_pos(
                            self.doc,
                            p_entry,
                            drag["annot"]["xref"],
                            cx - drag["offset_x"],
                            cy - drag["offset_y"],
                            drag["w"],
                            drag["h"],
                        )
                        op_lbl = "Anotasyon taşıma"
                        msg_ok = "✓ Anotasyon yeni konumuna taşındı (Ctrl+Z ile geri alınabilir)."
                    after = self._capture_pages_for_history([p_idx], include_contents=False)
                    self._cmd_history.record(op_lbl, before, after)
                    self._commit_page_edit(p_idx)
                    self.status_label.configure(text=msg_ok)
                except Exception as e:
                    messagebox.showerror("Hata", f"Anotasyon güncellenemedi:\n{e}")
            else:
                if drag["kind"] == "sticky":
                    self._toggle_sticky_bubble(p_entry["page_idx"], drag["annot"], drag["root_x"], drag["root_y"])
                elif drag["kind"] == "freetext":
                    self._open_freetext_editor(p_entry, cx, cy, drag["root_x"], drag["root_y"], existing_ft=drag["annot"])
                elif drag["kind"] == "stamp":
                    self._selected_stamp_ref = (p_entry["page_idx"], drag["annot"]["xref"])
                    self.status_label.configure(
                        text=f"Seçildi: {drag['annot'].get('label', 'İmza / Damga')} (Taşıyabilir, sağ-alt köşeden büyütebilir veya Delete ile silebilirsiniz)."
                    )
            return

        if self._active_crop_box is not None:
            self._finish_crop_box()
            return

        if self._active_measure is not None and self.interaction_mode == "measure":
            m = self._active_measure
            if m["kind"] == "distance" and m.get("dragged") and m.get("hover_disp") is not None:
                m["disp_pts"] = [m["disp_pts"][0], m["hover_disp"]]
                self._finish_active_measure()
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
        if self.interaction_mode == "measure" and self._active_measure is not None:
            self._finish_active_measure()
            return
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
        self._sel_anchor = (p_entry["page_idx"], lo)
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
            on_redact=self._redact_current_selection,
            on_ai_action=self.handle_selection_ai_action,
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
