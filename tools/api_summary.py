"""Summarize api_matrix JSONL on stdin as per-DLL CSV."""
import csv
import json
import sys


def report(rows, out):
    writer = csv.writer(out, lineterminator='\n')
    writer.writerow(['project','dll','static','ordinal','observed','observed_only',
                     'calls','case_or_shim','null_shim','resolved','absent','project_bindings','abi_conflicts'])
    for project in ['ReBF2','ReMaple']:
        group = [row for row in rows if row['project']==project]
        for dll in sorted({row['dll'] for row in group})+['TOTAL']:
            items = [row for row in group if dll=='TOTAL' or row['dll']==dll]
            writer.writerow([
                project, dll,
                sum(bool(x['owners']) for x in items),
                sum(bool(x['owners']) and x['api'].startswith('#') for x in items),
                sum(bool(x['calls']) for x in items),
                sum(bool(x['calls']) and not x['owners'] for x in items),
                sum(sum(x['calls'].values()) for x in items),
                sum('candidate' in x or 'implementation' in x for x in items),
                sum(x['status']=='stub' for x in items),
                sum(bool(x.get('resolved')) for x in items),
                sum(bool(x.get('absent')) for x in items),
                sum(bool(x.get('project_bindings')) for x in items),
                sum(x['status']=='conflict' for x in items)])


if __name__ == '__main__':
    report(list(map(json.loads,sys.stdin)),sys.stdout)
