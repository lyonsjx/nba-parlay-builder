"""Reviewed presentation-only colour migration; retains feature geometry/logic.

Writes a declaration inventory for visual review. Never touch logos/media or models.
"""
from pathlib import Path
import re,colorsys,json
ROOT=Path(__file__).resolve().parents[1]
ROLE='--md-sys-color-'
def rgb(value):
 h=value.lstrip('#');h=''.join(c*2 for c in h) if len(h) in (3,4) else h
 return tuple(int(h[i:i+2],16)/255 for i in (0,2,4))
def role(value,prop):
 r,g,b=rgb(value);h,l,s=colorsys.rgb_to_hls(r,g,b);h*=360;ch=max(r,g,b)-min(r,g,b)
 bg=prop in ('background','background-color');border=prop.startswith(('border','outline'));green=95<h<178 and s>.18;blue=178<=h<268 and s>.2;amber=20<h<75 and s>.3;red=(h<20 or h>330) and s>.3
 if 'shadow' in prop:return None
 if border:
  return 'primary' if green and ch>.24 else 'secondary' if blue and ch>.3 else 'outline-variant'
 if bg:
  if green and ch>.22:return 'primary' if l<.65 else 'primary-container'
  if blue and ch>.2:return 'secondary-container'
  if amber and ch>.1:return 'tertiary-container'
  if red and ch>.12:return 'error-container'
  return 'surface' if l>.98 else 'surface-container-low' if l>.84 else 'surface-dim' if l<.25 else 'surface-container'
 if green:return 'primary'
 if blue:return 'secondary'
 if amber:return 'tertiary'
 if red:return 'error'
 return 'on-surface' if l<.27 or l>.8 else 'on-surface-variant'
def migrate():
 audit=[]
 for p in sorted((ROOT/'web').glob('*.css')):
  if p.name.startswith('md-'):continue
  old=p.read_text();text=re.sub(r"@import url\('https://fonts.googleapis.com/[^;]+;\n?",'',old)
  def block(m):
   declarations=m[1];primary=bool(re.search(r'background(?:-color)?\s*:\s*#[0-9a-f]+',declarations,re.I) and any(role(v,'background')=='primary' for v in re.findall(r'background(?:-color)?\s*:\s*(#[0-9a-f]+)',declarations,re.I)))
   def declaration(d):
    prop=d[1].strip();value=d[2]
    if prop.startswith('--'):return d[0]
    if prop in ('font-family','font') and 'Barlow' in value:value=re.sub(r"'Barlow Condensed',?\s*",'',value)
    if prop=='box-shadow' and value.strip()!='none':return prop+':var(--md-elevation-1)'
    def color(c):
     target='on-primary' if prop=='color' and primary and c[0].lower() in ('#fff','#ffffff') else role(c[0],prop)
     if target is None:return c[0]
     audit.append({'file':str(p.relative_to(ROOT)),'property':prop,'old':c[0],'role':target});return 'var('+ROLE+target+')'
    if prop in ('background','background-color','color','border','border-color','border-top','border-bottom','border-left','border-right','border-top-color','outline','outline-color','fill','stroke'):value=re.sub(r'#[0-9a-fA-F]{3,8}\b',color,value);value=re.sub(r'\bwhite\b','var('+ROLE+('on-primary' if prop=='color' and primary else 'surface' if prop.startswith('background') else 'on-surface')+')',value)
    return prop+':'+value
   return '{'+re.sub(r'([\w-]+)\s*:\s*([^;{}]+)',declaration,declarations)+'}'
  text=re.sub(r'\{([^{}]*)\}',block,text)
  if text!=old:p.write_text(text)
 (ROOT/'reports/material3-redesign/palette-migration.json').write_text(json.dumps(audit,indent=2)+'\n');print('Reviewed declaration mappings:',len(audit))
if __name__=='__main__':migrate()
