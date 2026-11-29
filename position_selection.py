"""Mouse marquee selection for the flat positions Treeview."""
import tkinter as tk


class PositionBoxSelection:
    def __init__(self, tree, on_double_click):
        self.tree = tree
        self.on_double_click = on_double_click
        self.rows = ()
        self.dragging = False
        self.timer = None
        self.edges = [tk.Frame(tree, background="#2467a1", borderwidth=0, takefocus=False)
                      for _ in range(4)]
        tree.bind("<ButtonPress-1>", self.press)
        tree.bind("<Double-Button-1>", lambda event: self.press(event, double=True))
        tree.bind("<B1-Motion>", self.motion)
        tree.bind("<ButtonRelease-1>", self.release)
        tree.bind("<FocusOut>", self.finish, add="+")
        tree.bind("<Unmap>", self.finish, add="+")
        tree.bind("<Destroy>", self.finish, add="+")

    def first_visible(self):
        # Tk reports the vertical view in whole rows for a flat Treeview.
        return min(len(self.rows) - 1, round(self.tree.yview()[0] * len(self.rows)))

    def press(self, event, double=False):
        self.finish()
        if self.tree.identify_region(event.x, event.y) in ("heading", "separator"):
            return
        self.rows = self.tree.get_children()
        if not self.rows:
            return
        first = self.first_visible()
        bounds = self.tree.bbox(self.rows[first])
        if not bounds or event.y < bounds[1]:
            self.rows = ()
            return
        self.body_top, self.row_height = bounds[1], bounds[3]
        self.start = (event.x, event.y)
        self.anchor_y = first * self.row_height + event.y - self.body_top
        self.keep = set(self.tree.selection()) if event.state & 0x4 else set()
        self.double_row = self.tree.identify_row(event.y) if double and not event.state & 0x5 else ""
        # Native class bindings still handle normal clicks, Ctrl/Shift and column sizing.

    def motion(self, event):
        if not self.rows:
            return
        self.pointer = (event.x, event.y)
        if not self.dragging:
            if max(abs(event.x - self.start[0]), abs(event.y - self.start[1])) < 4:
                return
            self.dragging = True
        self.update_box()
        if self.timer is None and self.scroll_direction():
            self.timer = self.tree.after(65, self.scroll)
        return "break"

    def scroll_direction(self):
        top, bottom = self.tree.yview()
        y = self.pointer[1]
        if y <= self.body_top + 5 and top > 0:
            return -1
        if y >= self.tree.winfo_height() - 6 and bottom < 1:
            return 1
        return 0

    def scroll(self):
        self.timer = None
        direction = self.scroll_direction()
        if direction:
            self.tree.yview_scroll(direction, "units")
            self.update_box()
            if self.scroll_direction():
                self.timer = self.tree.after(65, self.scroll)

    def update_box(self):
        x, y = self.pointer
        first = self.first_visible()
        offset = first * self.row_height
        bottom = self.tree.winfo_height() - 2
        y = min(max(y, self.body_top), bottom)
        right_edge = self.tree.winfo_width() - 2
        left, right = sorted(min(max(px, 1), right_edge) for px in (self.start[0], x))
        low, high = sorted((self.anchor_y, offset + y - self.body_top))
        hit = ()
        bounds = self.tree.bbox(self.rows[first])
        if bounds and right >= bounds[0] and left < bounds[0] + bounds[2]:
            hit = self.rows[low // self.row_height : high // self.row_height + 1]
        selected = self.keep.union(hit)
        if selected != set(self.tree.selection()):
            self.tree.selection_set(*[row for row in self.rows if row in selected])

        anchor = min(max(self.body_top + self.anchor_y - offset, self.body_top), bottom)
        top, bottom = sorted((anchor, y))
        width, height = right - left + 1, bottom - top + 1
        lines = ((left, top, width, 1), (left, bottom, width, 1),
                 (left, top, 1, height), (right, top, 1, height))
        for edge, (x, y, w, h) in zip(self.edges, lines):
            edge.place(x=x, y=y, width=w, height=h)

    def release(self, event):
        if not self.rows:
            return
        self.motion(event)
        open_row = self.double_row and not self.dragging and self.tree.identify_row(event.y) == self.double_row
        if self.dragging:
            anchor = self.rows[min(len(self.rows) - 1, self.anchor_y // self.row_height)]
            if anchor in self.tree.selection():
                self.tree.focus(anchor)
        self.finish()
        if open_row:
            self.on_double_click(event)

    def finish(self, event=None):
        if self.timer is not None:
            self.tree.after_cancel(self.timer)
            self.timer = None
        if self.dragging and (event is None or event.type != tk.EventType.Destroy):
            for edge in self.edges:
                edge.place_forget()
        self.rows = ()
        self.dragging = False
