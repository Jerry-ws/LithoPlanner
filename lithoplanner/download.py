"""Download the author repository pinned to the recorded source commit."""
import argparse
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
URL = 'https://github.com/paatrickd/Lithography_scheduling_problem_instances.git'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--commit', help='Optional source commit to reproduce')
    args = parser.parse_args()
    target = ROOT / 'external/lithography_instances'
    if not target.exists():
        subprocess.run(['git', 'clone', URL, str(target)], check=True)
    command = ['git', '-c', 'safe.directory='+target.as_posix(), '-C', str(target)]
    remote = subprocess.check_output(command + ['remote', 'get-url', 'origin'], text=True).strip()
    if remote != URL:
        raise ValueError('Existing source directory has a different remote')
    if args.commit:
        subprocess.run(command + ['checkout', '--detach', args.commit], check=True)
    print(subprocess.check_output(command + ['rev-parse', 'HEAD'], text=True).strip())


if __name__ == '__main__':
    main()
