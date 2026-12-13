"""Deterministic readable text projection; raw source remains separately stored."""
import re
from html.parser import HTMLParser

class TextParser(HTMLParser):
    ignored = {'head','script','style','nav','footer','noscript','svg','template'}
    blocks = {'p','div','section','article','main','li','br','h1','h2','h3','h4','pre','tr','blockquote'}
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts=[]; self.hidden=[]
    def handle_starttag(self, tag, attrs):
        if tag in self.ignored: self.hidden.append(tag)
        elif not self.hidden and tag in self.blocks: self.parts.append('\n')
    def handle_endtag(self, tag):
        if self.hidden:
            if tag == self.hidden[-1]: self.hidden.pop()
        elif tag in self.blocks: self.parts.append('\n')
    def handle_data(self, data):
        if not self.hidden: self.parts.append(data)

def readable_text(raw):
    if not re.search(r'<(?:!doctype\s+html|html\b|body\b|article\b|p\b|div\b)',raw,re.I):
        return raw
    parser=TextParser(); parser.feed(raw); parser.close()
    return '\n'.join(line for part in ''.join(parser.parts).splitlines() if (line := ' '.join(part.split())))
