from pathlib import Path
import json,re
OUT=Path(__file__).parent;ROOT=OUT.parents[1];a=json.loads((OUT/'asset-manifest.json').read_text());assets=a['assets'];teams=json.loads(re.search(r'export const TEAMS=(.*);', (ROOT/'web/team-catalog.mjs').read_text()).group(1));by={r['id']:r for r in assets if r['kind']=='team'}
head='''# Asset sources and identity mapping

This release ships 4 reviewed team-logo thumbnails and 36 licensed historical player portraits. The other 26 teams use neutral abbreviation badges. Players without an exact reviewed NBA ID use initials. These are historical portraits, sometimes action photographs, not an official current-team headshot catalogue.

## Source decisions

- [NBA terms](https://www.nba.com/termsofuse): no redistribution licence was established for NBA CDN assets; this release does not use them.
- [TheSportsDB terms](https://api.thesportsdb.com/docs_terms_of_use.php): a provider response does not itself relicense the logos or portraits it references. No assets from this service are bundled.
- [Wikidata NBA.com player ID property P3647](https://www.wikidata.org/wiki/Property:P3647) joins exact NBA IDs to a Wikidata subject and its P18 photograph. NBA static-directory IDs validate the join. Names were used for discovery, never to construct runtime asset paths.
- Wikimedia Commons file-level metadata supplies creator, attribution, source, licence and thumbnail. Only explicitly reviewed public-domain or CC BY / CC BY-SA files were accepted. Discovery respects provider denials and rate limits. No authentication controls were bypassed.

File copyright licences do not grant trademark, endorsement or personality rights. Team marks identify matchups, with no implication of affiliation. No official headshot licence or universal NBA media permission is claimed. A licensed provider/pack would be needed for uniform current portraits and the remaining official logos. The implementation deliberately supports neutral fallbacks until those rights are available.

## Mapping rules

`team-catalog.mjs` covers all 30 stable NBA team IDs. A known numeric ID takes precedence over a conflicting current abbreviation. Aliases BRK/BK, CHO, PHO, GS, NY, NO, SA, WSH and UTAH normalize to current identifiers. Explicit historical SEA, NJN, VAN, NOH, NOK, CHH, SDC and KCK references keep historical labels and neutral badges; no modern logo is substituted. Unknown IDs/abbreviations remain neutral.

Portrait lookup accepts only an exact numeric NBA player ID from `visual-assets.mjs`. Missing IDs, names alone, unavailable images and unknown players cannot borrow another portrait. Visible player names and team text remain authoritative. Images are decorative (`alt=""`, hidden from assistive technology) because the adjacent text conveys identity.

## Team coverage

| NBA team ID | Team | Delivery |
|---|---|---|
'''
for id,t in teams.items():
 r=by.get(id);head+=f'| {id} | {t["abbreviation"]} · {t["name"]} | '+(f'[{r["license"]}]({r["source"]})' if r else 'Neutral abbreviation badge')+' |\n'
head+='''
## Player coverage and attribution

The source page links retain full file history and attribution. The subject link records the exact NBA ID join. Full metadata, hashes, byte counts and descriptions are in `asset-manifest.json`; raw source responses are retained alongside it. `/media-credits.html` provides the same credits within the app.

| NBA player ID | Player | Creator | Licence | Source / subject |
|---|---|---|---|---|
'''
for r in assets:
 if r['kind']!='player':continue
 creator=(r['artist'] or r['credit'] or 'See source').replace('|',' / ').replace('\n',' ')
 head+=f'| {r["id"]} | {r["name"]} | {creator} | [{r["license"]}]({r["licenseUrl"] or r["source"]}) | [File]({r["source"]}) · [NBA ID join]({r["subject"]}) |\n'
head+='''
## Delivery and failure behaviour

All media is local, content-addressed under `/media/<sha256-prefix>.<extension>`. The 40-file library totals 1,204,911 bytes; the largest file is 82,153 bytes. No runtime CDN query, external image request, proxy download or image-processing dependency is added. Initial page loads fetch only visible or nearby lazy portraits; matchup logos are eager/high priority. Dimensions are reserved, logos use `object-fit: contain`, and portraits use top-aligned circular framing without modifying the distributed thumbnail files.

The existing application asset graph versions HTML, CSS and JS imports. Images use stable content hashes plus the existing server Last-Modified/conditional-304 behaviour, without changing server cache policy. Identical URLs share the browser cache; identity nodes are reused across ordinary view rerenders. On error, the image is removed, initials/abbreviation remain, and the failed URL is suppressed for the page lifetime. No repeated retry loop runs. Media replacements require a new content hash and a new source/licence review.

## Reproduce or extend

Run `node --test tests/test_sports_identity.mjs` and `node reports/visual-redesign/verify_browser.cjs` against the isolated recorded fixture. The mapping suite checks all 30 teams, aliases, historical/unknown fallbacks, exact player-ID joins, local-only paths, licence evidence, file hashes, escaping, dimensions and eager/lazy markup. Browser checks cover actual error events, no retries and decoded-node reuse. Asset acquisition scripts are an audit trail, not a task to repeatedly redownload images. Reusing `publish_assets.py` rebuilds the catalogue/credits from the reviewed manifest; do not run network scripts as part of page serving or deployment.
'''
(OUT/'asset-sources.md').write_text(head)
