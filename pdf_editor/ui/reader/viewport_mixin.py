"""Render motoru, görünüm modları, zoom, sayfa döndürme ve okuma temaları."""

from pdf_editor.ui.reader._shared import *  # noqa: F401, F403


class ReaderViewportMixin:
    """Render motoru, görünüm modları, zoom, sayfa döndürme ve okuma temaları."""

    # ======================== 7. RENDER MOTORU & KESİN ANOTASYON HARİTALAMA ========================
    def _has_active_gesture(self) -> bool:
        return (
            self._active_stroke is not None
            or self._active_shape is not None
            or self._erasing_drag
            or self._drag_annot is not None
            or self._sel_start_info is not None
        )

    def _get_rendered_page_by_id(self, page_idx: int) -> dict | None:
        for p in self._rendered_pages:
            if p["page_idx"] == page_idx:
                return p
        return None

    def _on_canvas_configure(self, event):
        if getattr(self, "_app_closing", False):
            return
        new_size = (event.width, event.height)
        if new_size == self._last_canvas_size:
            return
        self._last_canvas_size = new_size
        if self.doc is not None and not self._has_active_gesture():
            if self._resize_job is not None:
                self.after_cancel(self._resize_job)
            self._resize_job = self.after(90, self.render_view)

    def _on_zoom_slider_change(self, value: float):
        if self._slider_job is not None:
            self.after_cancel(self._slider_job)
        self._slider_job = self.after(70, lambda v=value: self._apply_slider_zoom(v))

    def _apply_slider_zoom(self, value: float):
        self._slider_job = None
        self.fit_mode = None
        self.zoom_level = round(value, 2)
        self.lbl_zoom.configure(text=f"{int(self.zoom_level * 100)}%")
        self.render_view()

    def set_fit_to_page(self):
        self.fit_mode = "width" if self.view_mode == "continuous" else "page"
        self.render_view()

    def set_fit_to_width(self):
        self.fit_mode = "width"
        self.render_view()

    def zoom_in(self, anchor_screen: tuple[float, float] | None = None):
        if self.zoom_level < 5.0:
            step = max(self.zoom_level * 1.15, self.zoom_level + 0.08)
            self._zoom_to(min(5.0, round(step, 2)), anchor_screen=anchor_screen)

    def zoom_out(self, anchor_screen: tuple[float, float] | None = None):
        if self.zoom_level > 0.25:
            step = min(self.zoom_level / 1.15, self.zoom_level - 0.06)
            self._zoom_to(max(0.25, round(step, 2)), anchor_screen=anchor_screen)

    def _zoom_to(self, new_zoom: float, anchor_screen: tuple[float, float] | None = None):
        """İmlecin altındaki sayfa koordinatını koruyarak çarpımsal yakınlaştırma uygular."""
        anchor_info = None
        if anchor_screen is not None and self.doc is not None:
            sx, sy = anchor_screen
            cx = self.canvas.canvasx(sx)
            cy = self.canvas.canvasy(sy)
            p_idx_hit = self._find_page_at(cx, cy)
            if p_idx_hit is not None:
                p_ent = self._rendered_pages[p_idx_hit]
                anchor_info = (
                    p_ent["page_idx"],
                    (cx - p_ent["x"]) / max(1.0, p_ent["w"]),
                    (cy - p_ent["y"]) / max(1.0, p_ent["h"]),
                    sx,
                    sy,
                )

        self.fit_mode = None
        self.zoom_level = max(0.25, min(5.0, round(new_zoom, 2)))
        self.zoom_slider.set(min(5.0, max(0.25, self.zoom_level)))
        self.lbl_zoom.configure(text=f"{int(self.zoom_level * 100)}%")
        self.render_view()

        if anchor_info is not None:
            target_page, rel_x, rel_y, sx, sy = anchor_info
            target_box = None
            if self.view_mode == "continuous" and 0 <= target_page < len(self._continuous_layout):
                target_box = self._continuous_layout[target_page]
            else:
                target_box = self._get_rendered_page_by_id(target_page)
            if target_box is not None:
                sr = self.canvas.cget("scrollregion")
                if sr:
                    parts = [float(v) for v in str(sr).split()]
                    if len(parts) == 4:
                        total_w = max(1.0, parts[2] - parts[0])
                        total_h = max(1.0, parts[3] - parts[1])
                        new_cx = target_box["x"] + rel_x * target_box["w"]
                        new_cy = target_box["y"] + rel_y * target_box["h"]
                        self.canvas.xview_moveto(max(0.0, (new_cx - sx) / total_w))
                        self.canvas.yview_moveto(max(0.0, (new_cy - sy) / total_h))
                        if self.view_mode == "continuous":
                            # force=False ile zaten çizilmiş sayfaları tekrar rasterize etmeden sadece yeni girenleri ekle
                            self._sync_continuous_visible_pages(force=False)
        if self.doc is not None and hasattr(self, "_schedule_session_save"):
            self._schedule_session_save()

    def rotate_current_view(self):
        if self.doc is None:
            return
        self._close_sticky_popup()
        self._close_freetext_editor()
        self._clear_selection()
        p_idx = self.current_page
        before = self._capture_pages_for_history([p_idx], include_contents=False)
        page = self.doc[p_idx]
        page.set_rotation((page.rotation + 90) % 360)
        if 0 <= p_idx < len(self._page_sizes_pt):
            self._page_sizes_pt[p_idx] = (max(1.0, page.rect.width), max(1.0, page.rect.height))
        del page
        self.doc.reload_page(self.doc[p_idx])
        after = self._capture_pages_for_history([p_idx], include_contents=False)
        self._cmd_history.record(f"Sayfa {p_idx + 1} döndürme", before, after, clear_text=True, layout_changed=True)
        self._invalidate_page_cache(p_idx, clear_text=True)
        self._mark_unsaved(True)
        # Sayfa genişlik/yükseklik değiştiği için sürekli görünüm düzenini yenile
        self.render_view()
        self._refresh_right_panel_tabs()

    def _get_page_pixmap_and_image(self, page_idx: int, page: pymupdf.Page, dpi: int) -> tuple[pymupdf.IRect, Image.Image]:
        version = self._page_versions.get(page_idx, 0)
        cache_key = (page_idx, dpi, page.rotation, version, self.reading_theme)
        cached_img = self._page_image_cache.get(cache_key)
        if cached_img is not None:
            self._page_image_cache.move_to_end(cache_key)
            irect = pymupdf.IRect(0, 0, cached_img.width, cached_img.height)
            return irect, cached_img

        pix = page.get_pixmap(dpi=dpi, alpha=False, annots=True)
        img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
        img = apply_reading_theme_to_pil(img, self.reading_theme)
        img_bytes = img.width * img.height * 3
        self._page_image_cache[cache_key] = img
        self._page_image_cache.move_to_end(cache_key)
        self._cache_bytes_used += img_bytes
        while len(self._page_image_cache) > 1 and self._cache_bytes_used > MAX_RENDER_CACHE_BYTES:
            _, evicted = self._page_image_cache.popitem(last=False)
            self._cache_bytes_used = max(0, self._cache_bytes_used - evicted.width * evicted.height * 3)
        return pymupdf.IRect(pix.irect), img

    def _get_cached_raw_text(self, page_idx: int, page: pymupdf.Page):
        text_key = (page_idx, page.rotation)
        raw_text_data = self._raw_text_cache.get(text_key)
        if raw_text_data is not None:
            self._raw_text_cache.move_to_end(text_key)
            return raw_text_data
        raw_text_data = extract_raw_page_text(page)
        self._raw_text_cache[text_key] = raw_text_data
        while len(self._raw_text_cache) > MAX_RAW_TEXT_CACHE_PAGES:
            self._raw_text_cache.popitem(last=False)
        return raw_text_data

    def _extract_page_metadata(self, page_idx: int, page: pymupdf.Page, irect: pymupdf.IRect, page_x: int, page_y: int):
        ir = pymupdf.IRect(irect)
        version = self._page_versions.get(page_idx, 0)
        meta_key = (page_idx, ir.width, ir.height, page.rotation, version)
        cached_meta = self._proj_meta_cache.get(meta_key)
        if cached_meta is not None:
            self._proj_meta_cache.move_to_end(meta_key)
            pix_mat = cached_meta["pix_mat"]
            full_mat = cached_meta["full_mat"]
            base_chars = cached_meta["base_chars"]
            base_lines = cached_meta["base_lines"]
            base_stickies = cached_meta["base_stickies"]
            base_freetexts = cached_meta["base_freetexts"]
            base_inks = cached_meta["base_inks"]
            base_stamps = cached_meta.get("base_stamps", ())
            base_widgets = cached_meta.get("base_widgets", ())
            base_links = cached_meta.get("base_links", ())
        else:
            rot_mat = page.rotation_matrix
            pix_mat = page.rect.torect(irect)
            full_mat = rot_mat * pix_mat
            raw_text_data = self._get_cached_raw_text(page_idx, page)
            base_chars, base_lines = project_page_text(raw_text_data, full_mat, 0, 0)
            base_stickies, base_freetexts, base_inks = extract_page_annotations(
                page, full_mat, 0, 0, self._sticky_cache, self._freetext_meta
            )
            base_stamps = extract_page_stamps(page, full_mat, 0, 0)
            base_widgets = extract_page_widgets(page, full_mat, 0, 0)
            base_links = extract_page_links(page, pix_mat, self.total_pages)
            self._proj_meta_cache[meta_key] = {
                "pix_mat": pix_mat,
                "full_mat": full_mat,
                "base_chars": base_chars,
                "base_lines": base_lines,
                "base_stickies": base_stickies,
                "base_freetexts": base_freetexts,
                "base_inks": base_inks,
                "base_stamps": base_stamps,
                "base_widgets": base_widgets,
                "base_links": base_links,
            }
            while len(self._proj_meta_cache) > MAX_PROJ_META_CACHE_PAGES:
                self._proj_meta_cache.popitem(last=False)

        chars, lines_meta = offset_projected_text(base_chars, base_lines, float(page_x), float(page_y))
        sticky_annots, freetext_annots, ink_annots = offset_page_annotations(
            base_stickies, base_freetexts, base_inks, float(page_x), float(page_y), self._sticky_cache
        )
        stamps = offset_page_stamps(base_stamps, float(page_x), float(page_y))
        widgets = offset_page_widgets(base_widgets, float(page_x), float(page_y))
        links = offset_page_links(base_links, float(page_x), float(page_y))
        return chars, lines_meta, sticky_annots, freetext_annots, ink_annots, stamps, widgets, links, pix_mat, full_mat

    def render_view(self):
        if self.doc is None or self.total_pages == 0:
            return

        preserved_spans = [
            (p_i, lo_i, hi_i)
            for (p_i, lo_i, hi_i) in self._last_sel_spans
            if 0 <= p_i < self.total_pages
        ]
        preserved_page_range = (
            self._last_sel_page_and_range
            if (self._last_sel_page_and_range is not None and 0 <= self._last_sel_page_and_range[0] < self.total_pages)
            else None
        )
        preserved_anchor = (
            self._sel_anchor
            if (getattr(self, "_sel_anchor", None) is not None and 0 <= self._sel_anchor[0] < self.total_pages)
            else None
        )

        self._cancel_sel_drag_job()
        self._close_selection_toolbar()
        self._rendered_photos.clear()
        self._rendered_pages.clear()
        self._continuous_rendered_set.clear()
        self._continuous_page_entries.clear()
        self._continuous_page_photos.clear()
        self._sel_overlay_photo = None
        self._sel_overlay_photos.clear()
        self._sel_start_info = None
        self._last_sel_range = None
        self._last_sel_page_and_range = None
        self._last_sel_spans = []
        self._drawn_sel_sig = None
        self._last_hover_xref = None
        self._last_hover_link = None
        self._link_hover_status_active = False
        self.canvas.delete("all")

        canv_w = max(120, self.canvas.winfo_width())
        canv_h = max(120, self.canvas.winfo_height())

        first_p = self.doc[self.current_page]
        orig_w = max(1.0, first_p.rect.width)
        orig_h = max(1.0, first_p.rect.height)

        if self.fit_mode == "page":
            avail_w = max(80, canv_w - 48)
            avail_h = max(80, canv_h - 48)
            if self.view_mode == "double" and self.current_page + 1 < self.total_pages:
                second_p = self.doc[self.current_page + 1]
                total_pts_w = orig_w + second_p.rect.width + 16 * (72.0 / 96.0)
                max_pts_h = max(orig_h, second_p.rect.height)
                scale_pt = min(avail_w / total_pts_w, avail_h / max_pts_h)
            else:
                scale_pt = min(avail_w / orig_w, avail_h / orig_h)
            self.zoom_level = max(0.25, min(5.0, round(scale_pt * (72.0 / 96.0), 2)))
            self.zoom_slider.set(self.zoom_level)
            self.lbl_zoom.configure(text=f"{int(self.zoom_level * 100)}%")
        elif self.fit_mode == "width":
            avail_w = max(80, canv_w - 56)
            scale_pt = avail_w / orig_w
            self.zoom_level = max(0.25, min(3.0, round(scale_pt * (72.0 / 96.0), 2)))
            self.zoom_slider.set(self.zoom_level)
            self.lbl_zoom.configure(text=f"{int(self.zoom_level * 100)}%")

        dpi = max(24, int(96 * self.zoom_level))

        if self.view_mode == "single":
            self._render_single_page_mode(dpi, canv_w, canv_h)
        elif self.view_mode == "double":
            self._render_double_page_mode(dpi, canv_w, canv_h)
        elif self.view_mode == "continuous":
            self._render_continuous_mode(dpi, canv_w)

        self._render_find_highlights()
        self._draw_interactive_overlays()
        if preserved_spans:
            self._last_sel_spans = preserved_spans
            self._last_sel_page_and_range = preserved_page_range or preserved_spans[0]
            self._sel_anchor = preserved_anchor
            first_vis = next(
                (i for i, pe in enumerate(self._rendered_pages) if pe["page_idx"] == preserved_spans[0][0]),
                None,
            )
            if first_vis is not None:
                self._last_sel_range = (first_vis, preserved_spans[0][1], preserved_spans[0][2])
            self._highlight_selection_spans(preserved_spans)
        self._update_page_indicator(self.current_page)

    def _draw_page_shadow_and_image(
        self, x: int, y: int, img: Image.Image, extra_tag: str | None = None
    ) -> tuple[ImageTk.PhotoImage, int]:
        rect_tags = (extra_tag,) if extra_tag else ()
        img_tags = ("page_img", extra_tag) if extra_tag else ("page_img",)
        theme_info = READING_THEMES.get(self.reading_theme, READING_THEMES["normal"])
        self.canvas.create_rectangle(
            x - 1,
            y - 1,
            x + img.width + 1,
            y + img.height + 1,
            outline=theme_info["border_outline"],
            width=1,
            fill="#FFFFFF",
            tags=rect_tags,
        )
        photo = ImageTk.PhotoImage(img)
        self._rendered_photos.append(photo)
        img_item_id = self.canvas.create_image(x, y, anchor="nw", image=photo, tags=img_tags)
        return photo, img_item_id

    def _build_page_entry_dict(
        self,
        page_idx: int,
        page: pymupdf.Page,
        x: int,
        y: int,
        irect: pymupdf.IRect,
        img: Image.Image,
        dpi: int,
        canvas_img_id: int | None = None,
        photo: ImageTk.PhotoImage | None = None,
    ) -> dict:
        chars, lines_meta, stickies, freetexts, inks, stamps, widgets, links, pix_mat, full_mat = self._extract_page_metadata(
            page_idx, page, irect, x, y
        )
        return {
            "page_idx": page_idx,
            "x": x,
            "y": y,
            "w": img.width,
            "h": img.height,
            "dpi": dpi,
            "pix_mat": pix_mat,
            "inv_pix_mat": ~pix_mat,
            "full_mat": full_mat,
            "img": img,
            "canvas_img_id": canvas_img_id,
            "photo": photo,
            "chars": chars,
            "lines": lines_meta,
            "sticky_annots": stickies,
            "freetext_annots": freetexts,
            "ink_annots": inks,
            "stamp_annots": stamps,
            "widget_fields": widgets,
            "links": links,
        }

    def _append_rendered_page(
        self,
        page_idx: int,
        page: pymupdf.Page,
        x: int,
        y: int,
        irect: pymupdf.IRect,
        img: Image.Image,
        dpi: int,
        canvas_img_id: int | None = None,
        photo: ImageTk.PhotoImage | None = None,
    ):
        self._rendered_pages.append(
            self._build_page_entry_dict(page_idx, page, x, y, irect, img, dpi, canvas_img_id=canvas_img_id, photo=photo)
        )

    def _refresh_single_rendered_page(self, page_idx: int):
        """Tüm tuvali silip baştan kurmak yerine yalnızca değişen sayfanın görüntüsünü ve verisini yerinde günceller."""
        if self.doc is None:
            return
        list_idx = next((i for i, pe in enumerate(self._rendered_pages) if pe["page_idx"] == page_idx), -1)
        if list_idx < 0:
            self.render_view()
            return
        old_pe = self._rendered_pages[list_idx]
        img_id = old_pe.get("canvas_img_id")
        if img_id is None:
            self.render_view()
            return

        page = self.doc[page_idx]
        irect, img = self._get_page_pixmap_and_image(page_idx, page, old_pe["dpi"])
        if img.width != old_pe["w"] or img.height != old_pe["h"]:
            del page
            self.render_view()
            return

        new_photo = ImageTk.PhotoImage(img)
        self.canvas.itemconfigure(img_id, image=new_photo)
        new_pe = self._build_page_entry_dict(
            page_idx, page, old_pe["x"], old_pe["y"], irect, img, old_pe["dpi"],
            canvas_img_id=img_id, photo=new_photo,
        )
        del page

        self._rendered_pages[list_idx] = new_pe
        if self.view_mode == "continuous" and page_idx in self._continuous_page_entries:
            self._continuous_page_entries[page_idx] = new_pe
            self._continuous_page_photos[page_idx] = new_photo
            self._rendered_photos = [
                self._continuous_page_photos[p["page_idx"]]
                for p in self._rendered_pages
                if p["page_idx"] in self._continuous_page_photos
            ]
        else:
            old_photo = old_pe.get("photo")
            replaced = False
            for pi, ph_ref in enumerate(self._rendered_photos):
                if ph_ref is old_photo:
                    self._rendered_photos[pi] = new_photo
                    replaced = True
                    break
            if not replaced:
                self._rendered_photos.append(new_photo)

        self.canvas.delete("annot_hover")
        self.canvas.delete("link_hover")
        self._last_hover_xref = None
        self._last_hover_link = None
        if self._drawn_sel_sig is not None and self._last_sel_spans:
            self._drawn_sel_sig = None
            self._highlight_selection_spans(self._last_sel_spans)
        self._draw_interactive_overlays()

    def _draw_interactive_overlays(self):
        """Form Doldur modunda doldurulabilir AcroForm alanlarını, seçili damgadaysa boyut tutamacını çizer."""
        if not hasattr(self, "canvas"):
            return
        self.canvas.delete("form_field_overlay")
        if self.interaction_mode == "form":
            for p_entry in self._rendered_pages:
                for wf in p_entry.get("widget_fields", ()):
                    x0, y0, x1, y1 = wf["rect"]
                    if x1 - x0 < 2 or y1 - y0 < 2:
                        continue
                    is_ro = wf.get("readonly", False)
                    col = "#9CA3AF" if is_ro else "#4F46E5"
                    self.canvas.create_rectangle(
                        x0, y0, x1, y1,
                        outline=col,
                        width=1.6,
                        dash=(4, 2),
                        fill="" if is_ro else "#EEF2FF",
                        stipple="" if is_ro else "gray12",
                        tags="form_field_overlay",
                    )

    def _render_single_page_mode(self, dpi: int, canv_w: int, canv_h: int):
        page = self.doc[self.current_page]
        irect, img = self._get_page_pixmap_and_image(self.current_page, page, dpi)

        x = max(20, (canv_w - img.width) // 2)
        y = max(20, (canv_h - img.height) // 2)

        photo, img_id = self._draw_page_shadow_and_image(x, y, img)
        self.canvas.configure(scrollregion=(0, 0, max(canv_w, x + img.width + 20), max(canv_h, y + img.height + 20)))
        self._append_rendered_page(self.current_page, page, x, y, irect, img, dpi, canvas_img_id=img_id, photo=photo)

    def _render_double_page_mode(self, dpi: int, canv_w: int, canv_h: int):
        p1_idx = self.current_page
        p2_idx = self.current_page + 1 if self.current_page + 1 < self.total_pages else None

        page1 = self.doc[p1_idx]
        irect1, img1 = self._get_page_pixmap_and_image(p1_idx, page1, dpi)

        total_w = img1.width
        max_h = img1.height
        page2 = img2 = irect2 = None
        if p2_idx is not None:
            page2 = self.doc[p2_idx]
            irect2, img2 = self._get_page_pixmap_and_image(p2_idx, page2, dpi)
            total_w += img2.width + 16
            max_h = max(max_h, img2.height)

        start_x = max(20, (canv_w - total_w) // 2)
        y = max(20, (canv_h - max_h) // 2)

        ph1, id1 = self._draw_page_shadow_and_image(start_x, y, img1)
        self._append_rendered_page(p1_idx, page1, start_x, y, irect1, img1, dpi, canvas_img_id=id1, photo=ph1)

        if img2 is not None and page2 is not None and irect2 is not None:
            x2 = start_x + img1.width + 16
            ph2, id2 = self._draw_page_shadow_and_image(x2, y, img2)
            self._append_rendered_page(p2_idx, page2, x2, y, irect2, img2, dpi, canvas_img_id=id2, photo=ph2)

        self.canvas.configure(scrollregion=(0, 0, max(canv_w, start_x + total_w + 20), max(canv_h, y + max_h + 20)))

    def _update_page_indicator(self, page_idx: int):
        self.entry_page.delete(0, "end")
        self.entry_page.insert(0, str(page_idx + 1))
        self._highlight_active_left_thumb(page_idx)

    def _on_v_scrollbar_cmd(self, *args):
        self.canvas.yview(*args)
        if self.view_mode == "continuous":
            self._schedule_continuous_sync()

    def _on_canvas_yscroll_set(self, first, last):
        self.v_scrollbar.set(first, last)
        if self.view_mode == "continuous" and self._continuous_layout:
            self._schedule_continuous_sync()
        if self.doc is not None and hasattr(self, "_schedule_session_save"):
            self._schedule_session_save()

    def _schedule_continuous_sync(self):
        if getattr(self, "_app_closing", False) or self._cont_sync_job is not None:
            return
        self._cont_sync_job = self.after(16, self._run_scheduled_continuous_sync)

    def _run_scheduled_continuous_sync(self):
        self._cont_sync_job = None
        if self._active_stroke is not None or self._drag_annot is not None or self._erasing_drag:
            self._schedule_continuous_sync()
            return
        self._sync_continuous_visible_pages(force=False)

    def _render_continuous_mode(self, dpi: int, canv_w: int):
        """Tüm belge için sanal sayfa yerleşimi hesaplar ve yalnızca ekranda görünen sayfaları rasterize eder."""
        scale = dpi / 72.0
        y_offset = 20
        max_page_w = 0
        self._continuous_layout = []
        self._continuous_y_ends = []

        if len(self._page_sizes_pt) != self.total_pages:
            self._page_sizes_pt = [(max(1.0, p.rect.width), max(1.0, p.rect.height)) for p in self.doc]

        for i in range(self.total_pages):
            pt_w, pt_h = self._page_sizes_pt[i]
            pw = max(1, int(round(pt_w * scale)))
            ph = max(1, int(round(pt_h * scale)))
            x = max(20, (canv_w - pw) // 2)
            self._continuous_layout.append({
                "page_idx": i,
                "x": x,
                "y": y_offset,
                "w": pw,
                "h": ph,
                "dpi": dpi,
            })
            self._continuous_y_ends.append(y_offset + ph)
            max_page_w = max(max_page_w, pw)
            y_offset += ph + 20

        self._continuous_total_w = max(canv_w, max_page_w + 40)
        self._continuous_total_h = max(120, y_offset + 30)
        self.canvas.configure(scrollregion=(0, 0, self._continuous_total_w, self._continuous_total_h))

        # Geçerli sayfa ekranda değilse onun konumuna hizala
        if 0 <= self.current_page < len(self._continuous_layout):
            cur_box = self._continuous_layout[self.current_page]
            vy0 = self.canvas.canvasy(0)
            vy1 = vy0 + max(120, self.canvas.winfo_height())
            if cur_box["y"] + cur_box["h"] < vy0 or cur_box["y"] > vy1:
                self.canvas.yview_moveto(max(0.0, (cur_box["y"] - 18) / self._continuous_total_h))

        self._sync_continuous_visible_pages(force=True)

    def _sync_continuous_visible_pages(self, force: bool = False):
        if self.doc is None or self.view_mode != "continuous" or not self._continuous_layout:
            return

        canv_h = max(120, self.canvas.winfo_height())
        vy0 = self.canvas.canvasy(0)
        vy1 = vy0 + canv_h
        buf = 260

        # O(log N) ikili arama ile yalnızca görünür penceredeki sayfaları bul
        best_page = self.current_page
        best_ratio = 0.0
        target_indices: list[int] = []
        n_pages = len(self._continuous_layout)
        start_i = bisect.bisect_left(self._continuous_y_ends, vy0 - buf) if self._continuous_y_ends else 0

        for idx in range(start_i, n_pages):
            box = self._continuous_layout[idx]
            by0 = box["y"]
            if by0 > vy1 + buf:
                break
            by1 = by0 + box["h"]
            if by1 >= vy0 - buf:
                target_indices.append(box["page_idx"])
            overlap = min(vy1, by1) - max(vy0, by0)
            if overlap > 0:
                ratio = overlap / max(1.0, box["h"])
                if ratio > best_ratio:
                    best_ratio = ratio
                    best_page = box["page_idx"]

        if best_ratio == 0.0 and self._continuous_y_ends:
            fb_i = min(n_pages - 1, bisect.bisect_right(self._continuous_y_ends, vy0))
            best_page = self._continuous_layout[fb_i]["page_idx"]

        if best_page != self.current_page:
            self.current_page = best_page
            self._update_page_indicator(best_page)

        target_set = set(target_indices)
        if not force and target_set == self._continuous_rendered_set:
            return

        if force:
            self._continuous_rendered_set.clear()
            self._continuous_page_entries.clear()
            self._continuous_page_photos.clear()
            self._rendered_photos.clear()
            self._rendered_pages.clear()
            self._sel_overlay_photo = None
            self._sel_overlay_photos.clear()
            self._drawn_sel_sig = None
            self._sel_start_info = None
            self.canvas.delete("all")

        leaving = self._continuous_rendered_set - target_set
        for old_i in leaving:
            self.canvas.delete(f"cont_page_{old_i}")
            self._continuous_page_entries.pop(old_i, None)
            self._continuous_page_photos.pop(old_i, None)

        for i in target_indices:
            if i not in self._continuous_page_entries:
                box = self._continuous_layout[i]
                page = self.doc[i]
                irect, img = self._get_page_pixmap_and_image(i, page, box["dpi"])
                photo, img_id = self._draw_page_shadow_and_image(box["x"], box["y"], img, extra_tag=f"cont_page_{i}")
                entry = self._build_page_entry_dict(
                    i, page, box["x"], box["y"], irect, img, box["dpi"], canvas_img_id=img_id, photo=photo
                )
                del page
                self._continuous_page_photos[i] = photo
                self._continuous_page_entries[i] = entry

        self._continuous_rendered_set = target_set
        self._rendered_pages = [self._continuous_page_entries[i] for i in target_indices if i in self._continuous_page_entries]
        self._rendered_photos = [self._continuous_page_photos[i] for i in target_indices if i in self._continuous_page_photos]
        self._render_find_highlights()
        self._draw_interactive_overlays()
        if self._last_sel_spans:
            self._highlight_selection_spans(self._last_sel_spans)
