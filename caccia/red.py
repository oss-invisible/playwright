"""Put the old failure of B184 back: the public method sends the engine command and the engine answers it with an error."""
import pathlib

path = pathlib.Path("src/invisible_playwright/_juggler/server.py")
text = path.read_text(encoding="utf-8")
start = text.index("    def op_scroll_into_view(self, params: Dict) -> Any:")
end = text.index("    def op_screenshot(self, params: Dict) -> Any:", start)
old = ('    def op_scroll_into_view(self, params: Dict) -> Any:\n'
       '        self.page.send("Page.scrollIntoViewIfNeeded",\n'
       '                       {"frameId": self.frame.frame_id, "objectId": "b184-no-such-node"})\n\n')
path.write_text(text[:start] + old + text[end:], encoding="utf-8")
