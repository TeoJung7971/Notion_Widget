import unittest
from types import SimpleNamespace

from notion_widget import (
    NotionApiError,
    NotionClient,
    WeeklyWidget,
    callout_background,
    callout_icon,
    clamp_zoom,
    normalize_notion_id,
    notion_text_style,
    page_title,
    rich_text_plain,
    scaled_font_size,
    toggle_starts_expanded,
)


class WidgetHelpersTest(unittest.TestCase):
    def test_normalize_notion_id_from_url(self):
        url = (
            "https://app.notion.com/p/38798bc8caef804ba60ae106d578d3dc"
            "?v=18a98bc8caef8300aa0e08e289c403ed"
        )
        self.assertEqual(normalize_notion_id(url), "38798bc8caef804ba60ae106d578d3dc")

    def test_normalize_hyphenated_id(self):
        self.assertEqual(
            normalize_notion_id("38798bc8-caef-804b-a60a-e106d578d3dc"),
            "38798bc8caef804ba60ae106d578d3dc",
        )

    def test_rich_text_plain(self):
        self.assertEqual(rich_text_plain([{"plain_text": "Hello"}, {"plain_text": " world"}]), "Hello world")

    def test_callout_without_icon_has_no_fallback_symbol(self):
        self.assertEqual(callout_icon({"icon": None}), "")

    def test_callout_uses_emoji_icon(self):
        self.assertEqual(callout_icon({"icon": {"type": "emoji", "emoji": "💡"}}), "💡")

    def test_callout_uses_notion_background_color(self):
        self.assertEqual(callout_background("yellow_background"), "#FDECC8")
        self.assertEqual(callout_background("default"), "#F1F1EF")

    def test_page_title(self):
        page = {
            "properties": {
                "Name": {"type": "title", "title": [{"plain_text": "Week 26"}]},
                "Tags": {"type": "multi_select", "multi_select": []},
            }
        }
        self.assertEqual(page_title(page), "Week 26")

    def test_zoom_is_clamped(self):
        self.assertEqual(clamp_zoom(20), 60)
        self.assertEqual(clamp_zoom(240), 200)

    def test_font_sizes_are_recomputed_for_zoom(self):
        self.assertEqual(scaled_font_size(10, 150), 15)
        self.assertEqual(scaled_font_size(9, 60), 5)

    def test_only_top_level_toggles_start_expanded(self):
        self.assertTrue(toggle_starts_expanded(0))
        self.assertFalse(toggle_starts_expanded(1))
        self.assertFalse(toggle_starts_expanded(2))

    def test_notion_rich_text_annotations(self):
        item = {
            "plain_text": "Styled",
            "href": "https://example.com",
            "annotations": {
                "bold": True,
                "italic": True,
                "strikethrough": True,
                "underline": True,
                "code": False,
                "color": "yellow_background",
            },
        }
        self.assertEqual(
            notion_text_style(item),
            {
                "bold": True,
                "italic": True,
                "strikethrough": True,
                "underline": True,
                "code": False,
                "color": "yellow_background",
                "href": "https://example.com",
            },
        )

    def test_block_color_is_inherited_by_default_text(self):
        item = {"plain_text": "Red", "annotations": {"color": "default"}}
        self.assertEqual(notion_text_style(item, "red")["color"], "red")


class FakeText:
    def __init__(self):
        self.inserts = []
        self.tagged_ranges = []

    def insert(self, index, content, tags=()):
        self.inserts.append((content, tags))

    def index(self, index):
        return str(sum(len(content) for content, _ in self.inserts))

    def tag_add(self, tag, start, end):
        self.tagged_ranges.append((tag, start, end))


class CalloutRenderTest(unittest.TestCase):
    def test_callout_multiline_text_without_icon_has_no_first_line_indent(self):
        text = FakeText()
        widget = SimpleNamespace(text=text)

        def insert_rich_text(items, role="body", base_tags=(), inherited_color="default"):
            for item in items or []:
                text.insert("end", item.get("plain_text", ""), base_tags)

        widget._insert_rich_text = insert_rich_text
        widget._render_toggle_block = lambda *args: None
        widget._render_blocks = lambda blocks, depth, toggle_depth: WeeklyWidget._render_blocks(
            widget, blocks, depth, toggle_depth
        )

        widget._render_blocks(
            [
                {
                    "id": "callout-id",
                    "type": "callout",
                    "callout": {
                        "icon": None,
                        "color": "yellow_background",
                        "rich_text": [{"plain_text": "First sentence\nSecond sentence"}],
                    },
                }
            ],
            0,
            0,
        )

        self.assertEqual(
            "".join(content for content, _ in text.inserts),
            "First sentence\nSecond sentence\n",
        )
        self.assertTrue(all(tags == "callout_yellow_background" or tags == ("callout_yellow_background",) for _, tags in text.inserts))
        self.assertEqual(text.tagged_ranges, [("callout_yellow_background", "0", "31")])

    def test_callout_child_paragraph_keeps_same_alignment_and_background(self):
        text = FakeText()
        widget = SimpleNamespace(text=text)

        def insert_rich_text(items, role="body", base_tags=(), inherited_color="default"):
            for item in items or []:
                text.insert("end", item.get("plain_text", ""), base_tags)

        widget._insert_rich_text = insert_rich_text
        widget._render_toggle_block = lambda *args: None
        widget._render_blocks = lambda blocks, depth, toggle_depth: WeeklyWidget._render_blocks(
            widget, blocks, depth, toggle_depth
        )

        widget._render_blocks(
            [
                {
                    "id": "callout-id",
                    "type": "callout",
                    "callout": {
                        "icon": None,
                        "color": "yellow_background",
                        "rich_text": [{"plain_text": "First sentence"}],
                    },
                    "_children": [
                        {
                            "id": "paragraph-id",
                            "type": "paragraph",
                            "paragraph": {"rich_text": [{"plain_text": "Second sentence"}]},
                        }
                    ],
                }
            ],
            0,
            0,
        )

        self.assertEqual(
            "".join(content for content, _ in text.inserts),
            "First sentence\nSecond sentence\n",
        )
        self.assertEqual(text.tagged_ranges, [("callout_yellow_background", "0", "31")])


class FakeNotionClient(NotionClient):
    def __init__(self):
        super().__init__("secret_test", "38798bc8caef804ba60ae106d578d3dc")
        self.calls = []

    def _request(self, method, path, payload=None):
        self.calls.append((method, path, payload))
        if path.startswith("/databases/"):
            return {"data_sources": [{"id": "source-id"}]}
        if path == "/data_sources/source-id/query":
            return {"results": [{"id": "newest-page"}]}
        raise AssertionError(path)


class NotionClientTest(unittest.TestCase):
    def test_latest_page_uses_created_time_descending(self):
        client = FakeNotionClient()
        self.assertEqual(client.latest_page()["id"], "newest-page")
        method, path, payload = client.calls[-1]
        self.assertEqual((method, path), ("POST", "/data_sources/source-id/query"))
        self.assertEqual(
            payload["sorts"],
            [{"timestamp": "created_time", "direction": "descending"}],
        )

    def test_data_source_id_can_be_used_directly(self):
        client = NotionClient("secret_test", "38798bc8caef804ba60ae106d578d3dc")

        def fail_database(method, path, payload=None):
            if path.startswith("/databases/"):
                raise NotionApiError("Notion API 404: object_not_found")
            return {"results": [{"id": "page-from-source"}]}

        client._request = fail_database
        self.assertEqual(client.latest_page()["id"], "page-from-source")


class FakeRoot:
    def __init__(self):
        self.scheduled = []
        self.cancelled = []

    def after(self, delay, callback):
        self.scheduled.append((delay, callback))
        return "refresh-job"

    def after_cancel(self, job):
        self.cancelled.append(job)


class AutoSyncTest(unittest.TestCase):
    def make_widget(self, auto_sync, refresh_minutes=5, refresh_job=None):
        widget = SimpleNamespace(
            config=SimpleNamespace(auto_sync=auto_sync, refresh_minutes=refresh_minutes),
            root=FakeRoot(),
            refresh_job=refresh_job,
            _closing=False,
            refresh=lambda: None,
        )
        widget._cancel_scheduled_refresh = lambda: WeeklyWidget._cancel_scheduled_refresh(widget)
        return widget

    def test_auto_sync_off_does_not_schedule_refresh(self):
        widget = self.make_widget(False, refresh_job="old-job")

        WeeklyWidget._schedule_auto_refresh(widget)

        self.assertEqual(widget.root.cancelled, ["old-job"])
        self.assertEqual(widget.root.scheduled, [])
        self.assertIsNone(widget.refresh_job)

    def test_auto_sync_on_schedules_configured_interval(self):
        widget = self.make_widget(True, refresh_minutes=12)

        WeeklyWidget._schedule_auto_refresh(widget)

        self.assertEqual(widget.root.scheduled[0][0], 12 * 60_000)
        self.assertEqual(widget.refresh_job, "refresh-job")


if __name__ == "__main__":
    unittest.main()
