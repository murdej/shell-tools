#!/usr/bin/env python3

import argparse
import configparser
import datetime
import os
import re
import subprocess
import sys
import urllib.parse


GROUPS = ['deleted', 'new', 'reduced', 'growed']
GROUP_ABBR = {'d': 'deleted', 'n': 'new', 'r': 'reduced', 'g': 'growed'}
HUMAN_UNITS = ['KiB', 'MiB', 'GiB', 'TiB']
DEFAULT_STATS_DIR = '~/.local/var/du-stats'
SNAPSHOT_TS_FORMAT = '%Y%m%dT%H%M%S'


def warning(message):
	sys.stderr.write(message + '\n')


def die(message):
	warning(message)
	sys.exit(1)


# ---------- config ----------

def config_path():
	base = os.environ.get('XDG_CONFIG_HOME') or os.path.expanduser('~/.config')
	return os.path.join(base, 'dudiff.ini')


def get_stats_dir():
	path = DEFAULT_STATS_DIR
	cfg_file = config_path()
	if os.path.isfile(cfg_file):
		cp = configparser.ConfigParser()
		try:
			cp.read(cfg_file)
			path = cp.get('dudiff', 'stats_dir', fallback=DEFAULT_STATS_DIR)
		except configparser.Error as e:
			warning('Invalid config ' + cfg_file + ': ' + str(e) + ' (using default)')
			path = DEFAULT_STATS_DIR
	return os.path.expanduser(os.path.expandvars(path))


# ---------- du parsing ----------

def parse_du(lines):
	res = {}
	for line in lines:
		line = line.strip()
		if line:
			m = re.match('^([0-9]+)\\s+(.*)$', line)
			if m:
				res[m.group(2)] = int(m.group(1))
			else:
				warning('Ignore invalid line: ' + line)
	return res


def load_du_log(fname):
	with open(fname) as f:
		return parse_du(f)


def run_du():
	p = subprocess.run(['du', '.'], stdout=subprocess.PIPE, universal_newlines=True)
	if p.returncode != 0:
		warning('du finished with exit code ' + str(p.returncode))
	return p.stdout


# ---------- diff ----------

def compute_diff(list_o, list_n):
	log = {g: [] for g in GROUPS}

	for d, so in list_o.items():
		if d not in list_n:
			log['deleted'].append((d, so))
		else:
			sn = list_n[d]
			if sn > so:
				log['growed'].append((d, sn - so))
			elif sn < so:
				log['reduced'].append((d, so - sn))

	for d, sn in list_n.items():
		if d not in list_o:
			log['new'].append((d, sn))

	return log


# ---------- formatting / options ----------

def fmt_size(kib, human):
	if not human:
		return '%12d' % kib
	v = float(kib)
	i = 0
	while v >= 1024 and i < len(HUMAN_UNITS) - 1:
		v /= 1024
		i += 1
	return '%12s' % ('%.1f %s' % (v, HUMAN_UNITS[i]))


def parse_groups(s):
	res = []
	for token in s.split(','):
		token = token.strip().lower()
		if not token:
			continue
		if token in GROUPS:
			names = [token]
		elif all(c in GROUP_ABBR for c in token):
			names = [GROUP_ABBR[c] for c in token]
		else:
			raise argparse.ArgumentTypeError(
				"unknown group '%s' (use growed, reduced, new, deleted or letters g, r, n, d)" % token)
		for n in names:
			if n not in res:
				res.append(n)
	if not res:
		raise argparse.ArgumentTypeError('no group given')
	return res


def parse_limit(s):
	"""Returns ('count', n) or ('size', kib)."""
	s = s.strip()
	if re.match('^[0-9]+$', s):
		return ('count', int(s))
	m = re.match('^([0-9]+(?:\\.[0-9]+)?)\\s*([KMGT])(iB|B)?$', s, re.I)
	if not m:
		raise argparse.ArgumentTypeError(
			"invalid limit '%s' (use N, or size like 10MB, 5MiB, 1GiB)" % s)
	power = 'KMGT'.index(m.group(2).upper()) + 1
	base = 1024 if (m.group(3) or '').lower() == 'ib' else 1000
	return ('size', float(m.group(1)) * base ** power / 1024)


def parse_date(s):
	m = re.match('^(\\d{4})-(\\d{1,2})-(\\d{1,2})(?:T(\\d{2})(\\d{2}))?$', s)
	if not m:
		raise argparse.ArgumentTypeError("invalid date '%s' (use yyyy-m-d[THHMM])" % s)
	try:
		return datetime.datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)),
			int(m.group(4) or 0), int(m.group(5) or 0))
	except ValueError as e:
		raise argparse.ArgumentTypeError("invalid date '%s': %s" % (s, e))


def print_log(ls, title, human, limit):
	items = sorted(ls, key=lambda tup: -tup[1])
	if limit:
		kind, value = limit
		if kind == 'size':
			items = [it for it in items if it[1] >= value]
		else:
			items = items[:value]
	print(title + ":")
	for item in items:
		print('\t' + fmt_size(item[1], human) + ' ' + item[0])


# ---------- snapshots ----------

def snapshot_prefix(cwd):
	return urllib.parse.quote(cwd, safe='') + '__'


def save_snapshot(stats_dir, data):
	cwd = os.getcwd()
	os.makedirs(stats_dir, exist_ok=True)
	ts = datetime.datetime.now().strftime(SNAPSHOT_TS_FORMAT)
	path = os.path.join(stats_dir, snapshot_prefix(cwd) + ts + '.du')
	with open(path, 'w') as f:
		f.write(data)
	print('Saved: ' + path)


def list_snapshots(stats_dir, cwd):
	prefix = snapshot_prefix(cwd)
	res = []
	if not os.path.isdir(stats_dir):
		return res
	for name in os.listdir(stats_dir):
		if not name.startswith(prefix):
			continue
		m = re.match('^(\\d{8}T\\d{6})\\.du$', name[len(prefix):])
		if m:
			try:
				ts = datetime.datetime.strptime(m.group(1), SNAPSHOT_TS_FORMAT)
			except ValueError:
				continue
			res.append((ts, os.path.join(stats_dir, name)))
	res.sort()
	return res


def print_snapshots(stats_dir, cwd, human):
	snapshots = list_snapshots(stats_dir, cwd)
	if not snapshots:
		die('No snapshot of ' + cwd + ' in ' + stats_dir + ' (create one with -s)')
	print('Snapshots of ' + cwd + ':')
	for ts, path in snapshots:
		try:
			size = os.path.getsize(path)
		except OSError:
			size = 0
		print('\t' + ts.strftime('%Y-%m-%d %H:%M:%S') + '  ' + fmt_size(size // 1024, human) + '  ' + path)


def pick_snapshot(snapshots, target):
	if target is None:
		return snapshots[-1]
	return min(snapshots, key=lambda s: abs(s[0] - target))


# ---------- main ----------

def build_parser(stats_dir):
	epilog = (
		'Modes:\n'
		'  dudiff.py [options] old_du_output new_du_output   compare two saved du outputs\n'
		'  dudiff.py -s                                       save "du ." of the current directory\n'
		'  dudiff.py [options] -c [yyyy-m-d[THHMM]]           compare the current directory with a snapshot\n'
		'  dudiff.py [options] -s -c [yyyy-m-d[THHMM]]        save a snapshot and compare it with a previous one\n'
		'  dudiff.py [-h] -L                                  list snapshots of the current directory\n'
		'\n'
		'Snapshots are saved to: ' + stats_dir + '\n'
		'  file name: <absolute path of the directory, / encoded as %2F>__<YYYYMMDDTHHMMSS>.du\n'
		'Change the location in the config file ' + config_path() + ':\n'
		'  [dudiff]\n'
		'  stats_dir = ~/.local/var/du-stats\n'
	)
	p = argparse.ArgumentParser(
		prog='dudiff.py',
		add_help=False,
		formatter_class=argparse.RawDescriptionHelpFormatter,
		description='Compares two outputs of command du. Displays deleted, new, growed and reduced directories and size change.',
		epilog=epilog)
	p.add_argument('--help', action='help', help='show this help and exit')
	p.add_argument('-h', dest='human', action='store_true',
		help='human readable sizes (KiB, MiB, GiB, TiB)')
	p.add_argument('-t', dest='groups', type=parse_groups, metavar='GROUPS',
		help='show only given groups: growed, reduced, new, deleted (comma separated), '
			'or abbreviations: -tgn is the same as -t growed,new')
	p.add_argument('-l', dest='limit', type=parse_limit, metavar='LIMIT',
		help='limit: N = max N items in each group; sizes like 10MB, 5MiB, 1GiB = hide items '
			'with smaller difference')
	p.add_argument('-s', dest='save', action='store_true',
		help='run "du ." and save the result to the stats directory')
	p.add_argument('-L', '--list', dest='list', action='store_true',
		help='list saved snapshots of the current directory')
	p.add_argument('-c', dest='compare', nargs='?', const='', default=None, metavar='DATE',
		help='diff of the current directory against a saved snapshot; without DATE the latest one, '
			'with DATE (yyyy-m-d[THHMM]) the snapshot nearest to it')
	p.add_argument('files', nargs='*', metavar='du_output', help='old_du_output new_du_output')
	return p


def main():
	stats_dir = get_stats_dir()
	parser = build_parser(stats_dir)
	args = parser.parse_args()

	if args.list:
		if args.save or args.compare is not None or args.files:
			parser.error('-L cannot be combined with -s, -c or file arguments')
		print_snapshots(stats_dir, os.getcwd(), args.human)
		return

	if args.save or args.compare is not None:
		if args.files:
			parser.error('-s and -c cannot be combined with file arguments')
		target = None
		if args.compare:
			try:
				target = parse_date(args.compare)
			except argparse.ArgumentTypeError as e:
				parser.error(str(e))
		if args.compare is None:
			save_snapshot(stats_dir, run_du())
			return
		cwd = os.getcwd()
		# listed before saving, so the new snapshot is not compared with itself
		snapshots = list_snapshots(stats_dir, cwd)
		if not snapshots:
			if not args.save:
				die('No snapshot of ' + cwd + ' in ' + stats_dir + ' (create one with -s)')
			save_snapshot(stats_dir, run_du())
			warning('No previous snapshot of ' + cwd + ', nothing to compare with')
			return
		ts, path = pick_snapshot(snapshots, target)
		list_o = load_du_log(path)
		data = run_du()
		if args.save:
			save_snapshot(stats_dir, data)
		warning('Comparing with snapshot ' + ts.strftime('%Y-%m-%d %H:%M:%S') + ' (' + path + ')')
		list_n = parse_du(data.splitlines())
	else:
		if len(args.files) != 2:
			parser.error('expected old_du_output and new_du_output (or use -s / -c)')
		list_o = load_du_log(args.files[0])
		list_n = load_du_log(args.files[1])

	log = compute_diff(list_o, list_n)
	for title in GROUPS:
		if args.groups is None or title in args.groups:
			print_log(log[title], title, args.human, args.limit)


main()
