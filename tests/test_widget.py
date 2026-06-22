import unittest

from notion_widget import (
    NotionApiError,
    NotionClient,
    clamp_zoom,
    normalize_notion_id,
    notion_text_style,
    page_title,
    rich_text_plain,
    scaled_font_size,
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


if __name__ == "__main__":
    unittest.main()
