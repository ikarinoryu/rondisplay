"""Build the icon sprite inside index.html from the SVG files in system/web/icons (see its README).

Each file becomes one <symbol id="i-NAME">. Stroke colour, width and caps are stripped from the
paths so CSS (.ico, tokens --iconSize / --iconStroke) decides how every icon looks.
Run: system/python/python.exe system/app/build_icons.py
"""
import os, re

HERE = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(os.path.dirname(HERE), 'web')
ICONS_DIR = os.path.join(WEB, 'icons')
PAGE = os.path.join(WEB, 'index.html')

# symbol name: (file, drop the outer circle?)
ICONS = {
    'help':   ('question.svg', False),
    'sort':   ('arrow-up-down.svg', False),
    'add':    ('plus-sign.svg', False),
    'bin':    ('delete-02.svg', False),
    'edit':   ('pencil-edit-01.svg', False),
    'rename': ('text.svg', False),
    'send':   ('arrow-right-02.svg', False),
    'backup': ('download-04.svg', False),
    'close':  ('cancel-01.svg', False),
    'menu':   ('menu-01.svg', False),
    'duplicate': ('copy-01.svg', False),   # 2.152 My Folder Duplicate (dummy for now)
}

def symbol(name, file, drop_circle):
    svg = open(os.path.join(ICONS_DIR, file), encoding='utf-8').read()
    view = re.search(r'viewBox="([^"]+)"', svg).group(1)
    shapes = re.findall(r'<(?:path|circle|rect|line|polyline|polygon|ellipse)\b[^>]*/>', svg)
    if drop_circle:
        shapes = [s for s in shapes if not s.startswith('<circle')]
    shapes = [re.sub(r'\s+', ' ', s) for s in shapes]   # Illustrator files wrap long paths
    shapes = [re.sub(r'\s(?:stroke|stroke-width|stroke-linecap|stroke-linejoin|fill|style|class)="[^"]*"', '', s) for s in shapes]
    return f'<symbol id="i-{name}" viewBox="{view}">{"".join(shapes)}</symbol>'

def main():
    page = open(PAGE, encoding='utf-8').read()
    sprite = ('<!-- icons:start (made by system/app/build_icons.py from system/web/icons; do not edit by hand) -->\n'
              '<svg width="0" height="0" style="position:absolute" aria-hidden="true">\n'
              + '\n'.join(symbol(n, f, d) for n, (f, d) in ICONS.items())
              + '\n</svg>\n<!-- icons:end -->')
    new, n = re.subn(r'<!-- icons:start.*?<!-- icons:end -->', lambda m: sprite, page, flags=re.S)
    if n != 1:
        raise SystemExit('icons:start / icons:end markers not found once in index.html')
    if new != page:
        open(PAGE, 'w', encoding='utf-8', newline='').write(new)
    print(f'{len(ICONS)} icons written')

if __name__ == '__main__':
    main()
