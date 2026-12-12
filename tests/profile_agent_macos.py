"""Measure the agent path and its stdio peer separately, in bytes on Darwin."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import test_agent_path

def measure(binary, port, ca, python, peer, state):
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        samples = root / 'samples'
        instrument = root / 'peer.py'
        report = root / 'time'
        hook = '    request=json.loads(line)'
        source = peer.read_text()
        assert source.count(hook) == 1
        instrument.write_text(source.replace(hook, f"""    import resource
    with open({str(samples)!r},'a') as log:
        print(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,file=log)
{hook}"""))
        output = subprocess.check_output(['/usr/bin/time', '-l', '-o', report,
            binary, str(port), ca, python, instrument, state], timeout=15)
        for line in report.read_text().splitlines():
            if 'resident set size' in line or 'peak memory footprint' in line:
                print(line.strip())
        print('MCP peer RSS samples (bytes)', samples.read_text().split())
        return output

if __name__ == '__main__':
    if sys.platform != 'darwin':
        raise SystemExit('This measurement requires macOS')
    with patch.object(test_agent_path, 'run', measure):
        unittest.main(module=test_agent_path)
