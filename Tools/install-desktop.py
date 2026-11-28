#!/usr/bin/env python3
from pathlib import Path
import argparse
import os
root=Path(__file__).resolve().parent.parent

def quoted(value):
    value=str(value).replace('\\','\\\\\\\\').replace('"','\\\\"').replace('`','\\\\`').replace('$','\\\\$').replace('%','%%')
    return '"'+value+'"'

def install(previous_root=None):
    apps=Path(os.environ.get('XDG_DATA_HOME',str(Path.home()/'.local/share')))/'applications'
    apps.mkdir(parents=True,exist_ok=True)
    current=quoted(root/'START-PLAYHUB.sh')
    allowed=[quoted(root/'START-GAMEUP.sh'),current]
    if previous_root:
        previous=Path(previous_root)
        allowed.extend([quoted(previous/'START-GAMEUP.sh'),quoted(previous/'START-PLAYHUB.sh')])
    candidates=[apps/name for name in ('gameup-ubuntu.desktop','nusaplay.desktop','playhub.desktop')]
    targets=[p for p in candidates if p.is_file() and any(token in p.read_text(encoding='utf-8',errors='replace') for token in allowed)]
    if not targets:
        candidate=apps/'playhub.desktop'
        if candidate.exists():raise RuntimeError(f'Shortcut belongs to another application: {candidate}')
        targets=[candidate]
    content=('[Desktop Entry]\nVersion=1.0\nType=Application\nName=PlayHub\n'
             'Comment=PlayHub Game Station by Solusi Programmer\n'
             'Exec=/bin/bash '+current+'\n'
             'Icon='+str(root/'Assets/playhub-icon.png')+'\nStartupWMClass=Playhub\nTerminal=false\nCategories=Game;\n')
    for target in targets:
        target.write_text(content,encoding='utf-8');target.chmod(0o755)
        print('Shortcut updated:',target)

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--previous-root')
    install(parser.parse_args().previous_root)
