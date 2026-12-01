#!/usr/bin/env python3
"""One-off fix of ACKnowledge entity answers stored outside the form's "<id>;%;<name>" format (SCRUM-6598).

Two form errors left entries in afp_* entity values that the sync can't match to a WormBase object, and the Perl
upload scripts made bogus ABC tags from them:

  T  afp_transgene: the transgene search labels join a transgene's synonyms with " | ", which is also the separator
     between entities, so one picked transgene was stored as "<id>;%;<name1> | <name2> | ...". Each following
     entry that is a name of that same transgene (trp_publicname / trp_synonym) is dropped: the transgene keeps
     its first name, as the form stores it since ACKnowledge 8264813.
  B  afp_strain / afp_genestudied: an entry with one WormBase id written next to its name, e.g.
     "CB2070 ( WBStrain00004369 ) CB2070（WBStrain00004369）" or "gst-1 (WBGene00001749)", is stored as
     "<id>;%;<name>" when the id exists and, for strains, the name before it is the strain's name.

Only ACKnowledge submissions are changed (the sync's scope, in_author_scope), not answers of the older author first
pass forms. Anything else is left as it is and listed in skipped.tsv. Only the value changes: afp_timestamp is kept
(the sync dates the tags and decides the ACKnowledge scope from it), and each change is recorded in the _hst table.

Usage (from curation/scripts/agr_upload/pap_papers):
  python3 20261201_fix_afp_entity_format/fix_afp_entity_format.py [--apply] [--papers WBPaper00061072,...]
                                                                    [--out-dir DIR]

Without --apply it only writes the report (dry run). Environment: PSQL_HOST, PSQL_PORT, PSQL_DATABASE,
PSQL_USERNAME, PSQL_PASSWORD (Caltech DB). Output in --out-dir: changes.tsv (every changed entry and the whole value
before and after), skipped.tsv, summary.txt.
"""
import argparse
import csv
import os
import re
import sys
from collections import Counter
from typing import Dict, List, Optional, Set, Tuple

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from sync_ack_tags.author import in_author_scope  # noqa: E402
from sync_ack_tags.caltech import load  # noqa: E402

SEP = " | "
ID_SEP = ";%;"
STRAIN_ID = re.compile(r"WBStrain\d+")
GENE_ID = re.compile(r"WBGene\d+")


def transgene_names(cur) -> Dict[str, Set[str]]:
    """WBTransgene id -> its public name and synonyms"""
    names: Dict[str, Set[str]] = {}
    cur.execute("SELECT n.trp_name, p.trp_publicname, s.trp_synonym FROM trp_name n "
                "LEFT JOIN trp_publicname p USING (joinkey) LEFT JOIN trp_synonym s USING (joinkey)")
    for wbid, public, synonyms in cur.fetchall():
        entry = names.setdefault(wbid, set())
        if public:
            entry.add(public.strip())
        for synonym in (synonyms or "").split(SEP):
            if synonym.strip():
                entry.add(synonym.strip())
    return names


def fix_transgenes(value: str, names: Dict[str, Set[str]]) -> Tuple[str, List[dict]]:
    """drop the synonyms that follow their transgene; returns the new value and the changes"""
    out: List[str] = []
    changes: List[dict] = []
    current: Optional[Tuple[str, List[str]]] = None  # (id, names) of the last "<id>;%;<name>" entry

    def flush():
        if current is not None:
            out.append(current[0] + ID_SEP + current[1][0])

    for item in value.split(SEP):
        if ID_SEP in item:
            flush()
            wbid, name = item.split(ID_SEP, 1)
            current = (wbid, [name])
        elif current is not None and item.strip() in names.get(current[0], set()):
            current[1].append(item.strip())
            changes.append({"case": "T synonym dropped", "entry": item,
                            "new_entry": f"(a name of {current[0]})"})
        else:
            flush()
            current = None
            out.append(item)
    flush()
    return SEP.join(out), changes


def _label(item: str) -> str:
    return re.split(r"\s*[(（]", item.replace("\xa0", " ").strip(), 1)[0].strip()


def fix_ids_in_text(table: str, value: str, data) -> Tuple[str, List[dict], List[dict]]:
    """store entries with one WormBase id in their text as "<id>;%;<name>"; returns value, changes, skipped"""
    out, changes, skipped = [], [], []
    strain_names = {wbid: name for name, wbid in data.strain_by_name.items()}
    for item in value.split(SEP):
        if ID_SEP in item or not item.strip():
            out.append(item)
            continue
        pattern = STRAIN_ID if table == "afp_strain" else GENE_ID
        ids = sorted(set(pattern.findall(item)))
        if len(ids) != 1:
            out.append(item)
            continue
        wbid, label = ids[0], _label(item)
        if table == "afp_strain":
            known = strain_names.get(wbid)
            if known is None or known.lower() != label.lower():
                skipped.append({"entry": item, "reason": f"{wbid} is {known!r}, not {label!r}"})
                out.append(item)
                continue
            new = f"{wbid}{ID_SEP}{known}"
        else:
            if "WB:" + wbid not in data.gene_taxon:
                skipped.append({"entry": item, "reason": f"{wbid} is not a known gene"})
                out.append(item)
                continue
            new = f"{wbid.replace('WBGene', '')}{ID_SEP}{label}"
        out.append(new)
        changes.append({"case": "B id in the text", "entry": item, "new_entry": new})
    return SEP.join(out), changes, skipped


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="write the changes (default: dry run)")
    parser.add_argument("--papers", help="comma-separated WBPaper ids (default: all)")
    parser.add_argument("--out-dir", default=".", help="report directory")
    args = parser.parse_args()
    only = {p.replace("WBPaper", "") for p in args.papers.split(",")} if args.papers else None

    import psycopg2
    conn = psycopg2.connect(host=os.environ["PSQL_HOST"], port=os.environ.get("PSQL_PORT", "5432"),
                            dbname=os.environ["PSQL_DATABASE"], user=os.environ["PSQL_USERNAME"],
                            password=os.environ["PSQL_PASSWORD"])
    data = load(conn)
    cur = conn.cursor()
    names = transgene_names(cur)

    changes, skipped, updates = [], [], []
    for table in ("afp_transgene", "afp_strain", "afp_genestudied"):
        cur.execute(f"SELECT joinkey, {table} FROM {table} WHERE {table} IS NOT NULL AND {table} <> ''")
        for joinkey, value in sorted(cur.fetchall()):
            if (only and joinkey not in only) or not in_author_scope(joinkey, data):
                continue
            if table == "afp_transgene":
                new, paper_changes = fix_transgenes(value, names)
                paper_skipped: List[dict] = []
            else:
                new, paper_changes, paper_skipped = fix_ids_in_text(table, value, data)
            for change in paper_changes:
                changes.append({"wb_paper": "WBPaper" + joinkey, "table": table, **change,
                                "value_before": value, "value_after": new})
            for skip in paper_skipped:
                skipped.append({"wb_paper": "WBPaper" + joinkey, "table": table, **skip})
            if new != value:
                updates.append((table, joinkey, value, new))

    conn.rollback()
    if args.apply:
        # load() leaves its connection read only: the writes get their own
        wconn = psycopg2.connect(host=os.environ["PSQL_HOST"], port=os.environ.get("PSQL_PORT", "5432"),
                                 dbname=os.environ["PSQL_DATABASE"], user=os.environ["PSQL_USERNAME"],
                                 password=os.environ["PSQL_PASSWORD"])
        cur = wconn.cursor()
        for table, joinkey, old, new in updates:
            # the value only: afp_timestamp stays as it is, the change is recorded in the _hst table
            cur.execute(f"UPDATE {table} SET {table} = %s WHERE joinkey = %s AND {table} = %s", (new, joinkey, old))
            if cur.rowcount != 1:
                wconn.rollback()
                sys.exit(f"{table} {joinkey} changed since it was read: nothing applied")
            cur.execute(f"INSERT INTO {table}_hst (joinkey, {table}_hst) VALUES (%s, %s)", (joinkey, new))
        wconn.commit()

    os.makedirs(args.out_dir, exist_ok=True)
    fields = ["wb_paper", "table", "case", "entry", "new_entry", "value_before", "value_after"]
    with open(os.path.join(args.out_dir, "changes.tsv"), "w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields, delimiter="\t")
        writer.writeheader()
        writer.writerows(changes)
    with open(os.path.join(args.out_dir, "skipped.tsv"), "w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=["wb_paper", "table", "entry", "reason"], delimiter="\t")
        writer.writeheader()
        writer.writerows(skipped)
    counts = Counter((c["table"], c["case"]) for c in changes)
    lines = [f"{'APPLIED' if args.apply else 'DRY RUN'}: {len(updates)} values on "
             f"{len({u[1] for u in updates})} papers, {len(changes)} entries, {len(skipped)} skipped"]
    for (table, case), n in sorted(counts.items()):
        papers = {c["wb_paper"] for c in changes if (c["table"], c["case"]) == (table, case)}
        lines.append(f"{table}\t{case}\t{n} entries on {len(papers)} papers")
    with open(os.path.join(args.out_dir, "summary.txt"), "w") as fh:
        fh.write("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
