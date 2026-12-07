#!/usr/bin/env python3
'''Generate publication entries for vita.tex from Crossref metadata.

Usage:
    add-paper-stub.py DOI
        Print a new \\item for DOI, ready to paste into vita.tex.

    add-paper-stub.py --regen [vita.tex]
        Regenerate, in place, every \\item in vita.tex that has a \\showdoi.
        Co-first/co-senior markers (\\costar, \\cosenior) are carried over from
        the existing entry, matching authors by name. Problems are reported on
        stderr.

Per-DOI corrections live in paper-overrides.yaml (see the comment at its top).
'''
import argparse
import html
import json
import os
import re
import sys
import unicodedata

import requests
import yaml

BASE_URL = 'https://api.crossref.org/works/'
MARKERS = ('costar', 'cosenior')


def norm_doi(doi):
    for prefix in ['http://doi.org/',
            'https://doi.org/']:
        if doi.startswith(prefix):
            return doi[len(prefix):]
    return doi


def get_doi_meta(doi, cache=None):
    '''looks up doi metadata on crossref'''
    doi = norm_doi(doi)
    cache_file = None
    if cache:
        cache_file = os.path.join(cache, doi.replace('/', '_') + '.json')
        if os.path.exists(cache_file):
            with open(cache_file) as f:
                return json.load(f)['message']
    r = requests.get(BASE_URL + doi, timeout=60)
    if r.status_code != 200:
        raise IOError(f"Something bad happened (status code = {r.status_code})")
    if cache_file:
        os.makedirs(cache, exist_ok=True)
        with open(cache_file, 'w') as f:
            f.write(r.text)
    return r.json()['message']


def name_key(name):
    '''Normalised form of a name, for matching: ASCII, lower case, single spaces'''
    name = unicodedata.normalize('NFKD', name)
    name = name.encode('ascii', 'ignore').decode('ascii')
    name = re.sub(r'[^a-z ]', ' ', name.lower())
    return ' '.join(name.split())


def surname_key(name):
    '''Last word of the name, keeping hyphenated surnames whole'''
    words = name.split()
    if not words:
        return ''
    return '-'.join(name_key(p) for p in words[-1].split('-'))


def given_key(name):
    parts = name_key(name).split()
    return parts[0] if parts else ''


def is_lpc(name):
    key = name_key(name)
    return 'coelho' in key.split() and ('luis' in key.split() or key.startswith('l '))


def clean_chars(text):
    '''Normalise characters that Crossref uses but the CV does not'''
    text = text.replace('\xa0', ' ')
    text = text.replace('\u2010', '-').replace('\u2011', '-')
    return ' '.join(text.split())


def latex_escape(text):
    return re.sub(r'([&%#$_])', r'\\\1', text)


TAG_COMMANDS = {
    'i': '\\emph{',
    'em': '\\emph{',
    'b': '\\textbf{',
    'strong': '\\textbf{',
    'sub': '\\textsubscript{',
    'sup': '\\textsuperscript{',
}


def clean_text(text):
    '''Crossref text (may contain HTML/JATS tags and entities) to LaTeX'''
    out = []
    for part in re.split(r'(<[^>]+>)', text):
        tag = re.fullmatch(r'<(/?)\s*(?:[a-z]+:)?([a-z]+)[^>]*>', part, re.I)
        if tag:
            closing, name = tag.groups()
            name = name.lower()
            if name in TAG_COMMANDS:
                out.append('}' if closing else TAG_COMMANDS[name])
            # any other tag (<scp>, <span>, ...) is dropped
        else:
            out.append(latex_escape(html.unescape(part)))
    text = ''.join(out)
    # <i>T</i><i>rypanosoma</i> (as Wiley encodes small caps) -> one \emph
    text = re.sub(r'\\emph\{([^{}]*)\}\\emph\{', r'\\emph{\1', text)
    return clean_chars(text)


def crossref_authors(meta):
    '''Author names from Crossref.

    Returns (names, notes). Crossref gives the byline and the members of a
    consortium as one flat list, with nothing marking membership (and each
    publisher places the members differently), so a consortium entry is only
    reported: such papers need their byline in the overrides file.
    '''
    names = []
    notes = []
    for aut in meta.get('author', []):
        if 'name' in aut:
            names.append(aut['name'])
            notes.append(f'has consortium entry "{aut["name"]}"')
        elif 'given' in aut and 'family' in aut:
            names.append(f'{aut["given"]} {aut["family"]}')
        elif 'family' in aut:
            names.append(aut['family'])
        else:
            raise KeyError(f"Cannot format author: {aut}")
    return [clean_chars(n) for n in names], notes


def publication_year(meta):
    for pubkey in [
                'published-print',
                'published-online',
                'published',
                'issued',
                ]:
        if pubkey in meta:
            [date_parts] = meta[pubkey]['date-parts']
            if date_parts and date_parts[0]:
                return date_parts[0]
    raise IOError("Date information is missing.\n")


def venue(meta):
    '''Journal (or proceedings) name as LaTeX: "\\pubname{X}" plus any series'''
    containers = [clean_text(c) for c in meta.get('container-title', [])]
    if len(containers) == 1:
        return f'\\pubname{{{containers[0]}}}'
    if len(containers) == 2:
        # Book chapters: [series, book title]
        series, book = containers
        return f'\\pubname{{{book}}}, {series}'
    if meta.get('subtype') == 'preprint' and \
            meta.get('institution', [{}])[0].get('name') == 'bioRxiv':
        return '\\pubname{bioRxiv}'
    return None


PAGE_RE = re.compile(r'([A-Za-z]*-?\d+(?:\.\w+)?)-([A-Za-z]*-?\d+(?:\.\w+)?)')


def format_pages(pages):
    '''"2364-2370" -> "2364--2370"; also "I - 457-I - 460", "3761-3778.e16"'''
    pages = ''.join(str(pages).split())
    m = PAGE_RE.fullmatch(pages)
    if m:
        first, last = m.groups()
        return first if first == last else f'{first}--{last}'
    return pages


def locator(meta, override):
    '''Volume, issue and pages as LaTeX: "31(14):2364--2370" or None.

    Without a volume (book chapters, proceedings), just "pp.~23--32".
    An article number stands in for pages when there are none.
    '''
    def field(key, crossref_keys):
        if key in override:
            value = override[key]
        else:
            value = next((meta[k] for k in crossref_keys if meta.get(k)), None)
        return clean_text(str(value).replace('_', ' ')) if value else None

    volume = field('volume', ['volume'])
    issue = field('issue', ['issue'])
    pages = field('pages', ['page', 'article-number'])
    if issue:
        issue = re.sub(r'(?<=\w)-(?=\w)', '--', issue)
    if pages:
        pages = format_pages(pages)
    if volume:
        loc = volume
        if issue:
            loc += f'({issue})'
        if pages:
            loc += f':{pages}'
        return loc
    if pages:
        return f'pp.~{pages}' if '--' in pages else pages
    return None


def reformat_meta(meta, override=None):
    override = override or {}
    [title] = meta['title']
    authors, notes = crossref_authors(meta)
    if 'authors' in override:
        authors = [clean_chars(a) for a in override['authors']]
        notes = ['authors from override']
    renames = override.get('names', {})
    authors = [renames.get(a, a) for a in authors]
    if 'journal' in override:
        journal = f'\\pubname{{{override["journal"]}}}'
    else:
        journal = venue(meta)
    return {
        'Title': override.get('title', clean_text(title)),
        'Authors': authors,
        'Journal': journal,
        'Locator': locator(meta, override),
        'Doi': override.get('doi', meta['DOI']),
        'Year': override['year'] if 'year' in override else publication_year(meta),
        'Notes': notes,
    }


def format_entry(remeta, markers=None):
    '''Build the \\item line. markers: list of new-author-index -> marker name'''
    markers = markers or {}
    authors = []
    for i, aut in enumerate(remeta['Authors']):
        if is_lpc(aut):
            aut = f'\\textbf{{{aut}}}'
        if i in markers:
            aut += f'\\{markers[i]}'
        authors.append(aut)
    authors = ', '.join(authors)
    journal = remeta['Journal'] or '\\pubname{?}'
    if remeta.get('Locator'):
        journal += f', {remeta["Locator"]}'
    return (f'\\item {authors}, \\emph{{{remeta["Title"]}}}, in {journal}, '
            f'{remeta["Year"]} \\showdoi{{{remeta["Doi"]}}}')


def parse_old_authors(body):
    '''Authors of an existing entry: list of (name, marker or None)'''
    head = body.split('\\emph{', 1)[0]
    head = ' '.join(head.split())
    out = []
    for piece in re.split(r',|;|\band\b', head):
        marker = None
        for m in MARKERS:
            if f'\\{m}' in piece:
                marker = m
        name = re.sub(r'\\(?:' + '|'.join(MARKERS) + r')(?:\{\})?', '', piece)
        name = re.sub(r'\\text(?:bf|it)\{([^}]*)\}', r'\1', name)
        name = name.replace('{', '').replace('}', '').strip()
        if name:
            out.append((name, marker))
    return out


def carry_markers(old_authors, new_authors):
    '''Map markers from old author list onto new one.

    Returns (markers, problems), markers being {new index: marker}
    '''
    markers = {}
    problems = []
    new_full = [name_key(a) for a in new_authors]
    new_sur = [surname_key(a) for a in new_authors]
    for name, marker in old_authors:
        if marker is None:
            continue
        hits = [i for i, k in enumerate(new_full) if k == name_key(name)]
        if len(hits) != 1:
            hits = [i for i, k in enumerate(new_sur) if k == surname_key(name)]
        if len(hits) != 1:
            hits = [i for i, a in enumerate(new_authors)
                        if given_key(a) == given_key(name)]
        if len(hits) == 1:
            markers[hits[0]] = marker
        else:
            problems.append(f'could not place \\{marker} of "{name}"')
    return markers, problems


def load_overrides(path):
    if not path or not os.path.exists(path):
        return {}
    with open(path, encoding='utf-8') as f:
        data = yaml.safe_load(f) or {}
    return {norm_doi(str(k)).lower(): v for k, v in data.items()}


ENTRY_RE = re.compile(r'\\item ((?:(?!\\item\b).)*?)\\showdoi\{([^}]+)\}', re.S)


def regen(texfile, overrides, cache):
    with open(texfile, encoding='utf-8') as f:
        src = f.read()

    def replace(match):
        body, doi = match.groups()
        override = overrides.get(doi.lower(), {})
        lookup = override.get('lookup', doi)
        try:
            meta = get_doi_meta(lookup, cache)
            remeta = reformat_meta(meta, override)
        except Exception as e:
            sys.stderr.write(f'{doi}: ERROR {e!r}; entry left unchanged\n')
            return match.group(0)
        if lookup != doi and 'doi' not in override:
            remeta['Doi'] = norm_doi(lookup)
        elif remeta['Doi'].lower() == doi.lower():
            # Crossref sometimes lower-cases DOIs; keep them as written
            remeta['Doi'] = doi
        old = parse_old_authors(body)
        markers, problems = carry_markers(old, remeta['Authors'])
        new = format_entry(remeta, markers)

        report = list(remeta['Notes']) + problems
        old_names = [name_key(n) for n, _ in old]
        new_names = [name_key(n) for n in remeta['Authors']]
        if old_names != new_names:
            report.append(f'authors changed ({len(old_names)} -> {len(new_names)})')
        if not re.search(r'\b' + str(remeta['Year']) + r'\b', body.split('\\emph{', 1)[-1]):
            report.append(f'year is now {remeta["Year"]}')
        if remeta['Journal'] is None:
            report.append('journal unknown')
        if remeta['Locator'] is None and remeta['Journal'] != '\\pubname{bioRxiv}':
            report.append('no volume/pages')
        if not any(is_lpc(a) for a in remeta['Authors']):
            report.append('own name not found (not bolded)')
        if report:
            sys.stderr.write(f'{doi}: ' + '; '.join(report) + '\n')
        return new

    out = ENTRY_RE.sub(replace, src)
    with open(texfile, 'w', encoding='utf-8') as f:
        f.write(out)


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__,
            formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('doi', nargs='?', help='DOI to print an entry for')
    parser.add_argument('--regen', nargs='?', const='vita.tex', metavar='TEXFILE',
            help='regenerate all entries of TEXFILE (default: vita.tex) in place')
    parser.add_argument('--overrides', default=os.path.join(
            os.path.dirname(os.path.abspath(__file__)), 'paper-overrides.yaml'))
    parser.add_argument('--cache', help='directory to cache Crossref responses in')
    args = parser.parse_args(argv[1:])

    overrides = load_overrides(args.overrides)
    if args.regen:
        regen(args.regen, overrides, args.cache)
        return
    if not args.doi:
        parser.error('give a DOI or --regen')
    doi = norm_doi(args.doi)
    override = overrides.get(doi.lower(), {})
    meta = get_doi_meta(override.get('lookup', doi), args.cache)
    remeta = reformat_meta(meta, override)
    for note in remeta['Notes']:
        sys.stderr.write(f'Note: {note}\n')
    if remeta['Journal'] is None:
        sys.stderr.write('Could not parse journal. Please add manually\n')
    print()
    print(format_entry(remeta))
    print()


if __name__ == '__main__':
    main(sys.argv)
