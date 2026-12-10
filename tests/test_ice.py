"""ICE: candidate lines, priorities, and live connectivity between two agents and against github.com/pion/ice (tests/peers/ice; set ICE_PEER to its binary)."""
import os,socket,subprocess,time,unittest
from support import compile,run

PEER=os.environ.get('ICE_PEER','/root/neo/oracle/ice/icepeer')
def ports():
    found=[]
    while len(found)<2:
        with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as s:
            s.bind(('127.0.0.1',0));found.append(s.getsockname()[1])
    return found
class IceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.check=compile('tests/ice_check.neo','ice-check');cls.live=compile('tests/ice_live.neo','ice-live')
    def test_candidate_lines_and_priorities(self):
        lines=['candidate:1 1 udp 2130706431 192.0.2.1 5000 typ host','a=candidate:842163049 1 udp 1694498815 203.0.113.7 61000 typ srflx raddr 192.0.2.1 rport 5000 generation 0 ufrag abcd',
            '4 2 UDP 16777215 2001:db8::5 3478 typ relay raddr 203.0.113.7 rport 61000','candidate:1 1 udp x 192.0.2.1 5000 typ host','candidate:1 1 udp 1 192.0.2.1 5000 host','candidate:1 1 udp 1 192.0.2.1 70000 typ host','']
        out=run(self.check,data='\n'.join(lines).encode()).decode().splitlines()
        self.assertEqual(out[0],'candidate:1 1 udp 2130706431 192.0.2.1 5000 typ host | host 192.0.2.1 5000  0')
        self.assertEqual(out[1],'candidate:842163049 1 udp 1694498815 203.0.113.7 61000 typ srflx raddr 192.0.2.1 rport 5000 | srflx 203.0.113.7 61000 192.0.2.1 5000')
        self.assertEqual(out[2],'candidate:4 2 UDP 16777215 2001:db8::5 3478 typ relay raddr 203.0.113.7 rport 61000 | relay 2001:db8::5 3478 203.0.113.7 61000')
        self.assertEqual(out[3:6],['bad']*3)
        # RFC 8445 5.1.2.1 and 6.1.2.3.
        g,d=2130706431,1694498815
        self.assertEqual(out[6],'priorities %d %d %d %d pair %d %d'%(g,d,(110<<24)+(65535<<8)+254,255,(d<<32)+2*g+1,(d<<32)+2*g))
    def pair(self,a,b,settle=.3):
        first=subprocess.Popen(a,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL);time.sleep(settle)
        try:second=subprocess.run(b,capture_output=True,timeout=30).stdout.decode();return first.communicate(timeout=30)[0].decode(),second
        finally:first.kill()
    def test_two_agents_connect(self):
        a,b=ports();controlled,controlling=self.pair([self.live,'controlled',str(b),str(a)],[self.live,'controlling',str(a),str(b)],0)
        self.assertIn('state 2 role controlling route 127.0.0.1:%d heard [hello from neo]'%b,controlling);self.assertIn('state 2 role controlled route 127.0.0.1:%d heard [hello from neo]'%a,controlled)
    def test_role_conflict_is_settled(self):
        a,b=ports();one,two=self.pair([self.live,'both-b',str(b),str(a)],[self.live,'both-a',str(a),str(b)],0)
        self.assertIn('state 2 ',one);self.assertIn('state 2 ',two);self.assertEqual(sorted(('role controlling' in t) for t in (one,two)),[False,True])
    def test_wrong_password_never_connects(self):
        # The side that holds the wrong password cannot verify any answer, so it never gets a route.
        a,b=ports();one,two=self.pair([self.live,'controlled',str(b),str(a),'not the right password at all'],[self.live,'controlling',str(a),str(b)],0)
        self.assertIn('route none',one)
    @unittest.skipUnless(os.path.exists(PEER),'no ICE peer binary')
    def test_connects_to_another_implementation_as_controlling(self):
        a,b=ports();theirs,ours=self.pair([PEER,'controlled',str(b),str(a)],[self.live,'controlling',str(a),str(b)])
        self.assertIn('state 2 role controlling route 127.0.0.1:%d heard [hello from pion]'%b,ours);self.assertIn('state Connected',theirs);self.assertIn('heard [hello from neo]',theirs)
    @unittest.skipUnless(os.path.exists(PEER),'no ICE peer binary')
    def test_connects_to_another_implementation_as_controlled(self):
        a,b=ports();ours,theirs=self.pair([self.live,'controlled',str(b),str(a)],[PEER,'controlling',str(a),str(b)],0)
        self.assertIn('state 2 role controlled route 127.0.0.1:%d heard [hello from pion]'%a,ours);self.assertIn('state Connected',theirs);self.assertIn('heard [hello from neo]',theirs)

if __name__=='__main__':unittest.main()
