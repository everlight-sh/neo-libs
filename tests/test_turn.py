"""The TURN client against a server built on github.com/pion/turn (tests/peers/turn; set TURN_PEER to its binary)."""
import os,socket,subprocess,time,unittest
from support import compile,run

PEER=os.environ.get('TURN_PEER','/root/neo/oracle/turn/turnpeer')
@unittest.skipUnless(os.path.exists(PEER),'no TURN server binary')
class TurnTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.binary=compile('tests/turn_live.neo','turn-live')
        with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as s:
            s.bind(('127.0.0.1',0));cls.port=s.getsockname()[1]
        cls.server=subprocess.Popen([PEER,str(cls.port)],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL);cls.server.stdout.readline()
    @classmethod
    def tearDownClass(cls):cls.server.kill();cls.server.wait()
    def test_allocates_and_relays_both_ways(self):
        self.assertEqual(run(self.binary,str(self.port)).decode().splitlines(),['first 401','allocated ok relay 127.0.0.1 mapped 127.0.0.1 own port lifetime 600','permit ok',
            'peer got [to the peer] from the relay yes','client got [to the client] channel 0 from 127.0.0.1 peer port','bind ok','peer got [by channel]','client got [channel back] channel 16385',
            'refresh ok lifetime 300 other transaction -1 changed -1','release ok lifetime 0','permit after release -1'])
    def test_wrong_password_is_refused(self):
        lines=run(self.binary,str(self.port),'nope').decode().splitlines()
        self.assertEqual(lines[0],'first 401');self.assertTrue(lines[1].startswith('allocated error 4'),lines)

if __name__=='__main__':unittest.main()
