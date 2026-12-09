"""A realtime session against an independent WebSocket server that speaks the
event protocol: session set-up, audio in and out, a function call, an
interruption, and an orderly close."""
import base64,hashlib,json,os,unittest
from support import compile,run
from test_network import peer,request
from test_websocket_live import client_frame,frame

def send(c,obj):
    data=json.dumps(obj).encode();n=len(data)
    c.sendall(bytes([129])+(bytes([n]) if n<126 else bytes([126])+n.to_bytes(2,'big') if n<65536 else bytes([127])+n.to_bytes(8,'big'))+data)
def receive(c):
    op,payload=client_frame(c);assert op==1,op;return json.loads(payload)

class RealtimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.binary=compile('tests/realtime.neo','realtime')
    def test_voice_turn_with_tool_and_interruption(self):
        speech=os.urandom(4800);seen={}
        def handler(c,stop):
            header,_=request(c);assert header.startswith(b'GET /v1/realtime?model=test-realtime HTTP/1.1'),header
            assert b'authorization: bearer test-key' in header.lower()
            key=next(line.split(b':',1)[1].strip() for line in header.split(b'\r\n') if line.lower().startswith(b'sec-websocket-key:'))
            c.sendall(b'HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: '+base64.b64encode(hashlib.sha1(key+b'258EAFA5-E914-47DA-95CA-C5AB0DC85B11').digest())+b'\r\n\r\n')
            send(c,{'type':'session.created','session':{'id':'sess_1','type':'realtime'}})
            update=receive(c);assert update['type']=='session.update' and update['session']['instructions']=='Be brief.',update
            send(c,{'type':'session.updated','session':{'id':'sess_1','instructions':'Be brief.'}})
            audio=receive(c);assert audio['type']=='input_audio_buffer.append';seen['audio']=base64.b64decode(audio['audio'])
            assert receive(c)=={'type':'input_audio_buffer.commit'}
            assert receive(c)=={'type':'conversation.item.create','item':{'type':'message','role':'user','content':[{'type':'input_text','text':'And in Paris?'}]}}
            assert receive(c)=={'type':'response.create'}
            # A response that asks for a tool, with an event the client does not know.
            send(c,{'type':'response.created','response':{'id':'resp_1','status':'in_progress'}});send(c,{'type':'rate_limits.updated','rate_limits':[]})
            send(c,{'type':'response.function_call_arguments.delta','item_id':'item_call','delta':'{"city":'})
            send(c,{'type':'response.output_item.done','item':{'id':'item_call','type':'function_call','call_id':'call_1','name':'get_weather','arguments':'{"city":"Paris"}'}})
            send(c,{'type':'response.done','response':{'id':'resp_1','status':'completed'}})
            output=receive(c);assert output['type']=='conversation.item.create' and output['item']['type']=='function_call_output' and output['item']['call_id']=='call_1',output
            assert json.loads(output['item']['output'])=={'celsius':18,'asked':{'city':'Paris'}}
            assert receive(c)=={'type':'response.create'}
            # The spoken answer, under both generations of event names, until the user speaks over it.
            send(c,{'type':'response.created','response':{'id':'resp_2','status':'in_progress'}})
            send(c,{'type':'response.output_audio.delta','item_id':'item_speech','delta':base64.b64encode(speech[:2400]).decode()})
            send(c,{'type':'response.output_audio_transcript.delta','item_id':'item_speech','delta':'Eighteen '})
            send(c,{'type':'response.audio.delta','item_id':'item_speech','delta':base64.b64encode(speech[2400:]).decode()})
            send(c,{'type':'response.audio_transcript.delta','item_id':'item_speech','delta':'degrees'})
            send(c,{'type':'input_audio_buffer.speech_started','item_id':'item_user'})
            assert receive(c)=={'type':'response.cancel'}
            assert receive(c)=={'type':'conversation.item.truncate','item_id':'item_speech','content_index':0,'audio_end_ms':120}
            # A call the cancelled response had asked for must never be run.
            send(c,{'type':'response.output_item.done','item':{'id':'item_late','type':'function_call','call_id':'call_2','name':'get_weather','arguments':'{}'}})
            send(c,{'type':'response.done','response':{'id':'resp_2','status':'cancelled'}})
            send(c,{'type':'error','error':{'type':'invalid_request_error','message':'nothing to cancel','event_id':'evt_9'}})
            send(c,{'type':'input_audio_buffer.speech_stopped','item_id':'item_user'})
            send(c,{'type':'response.output_text.delta','item_id':'item_text','delta':'ok'})
            send(c,{'type':'conversation.item.input_audio_transcription.completed','item_id':'item_user','transcript':'Thanks, stop.'})
            assert client_frame(c)==(8,b'\x03\xe8');c.sendall(frame(8,b'\x03\xe8'))
        with peer(handler) as port:out=run(self.binary,port).decode().splitlines()
        self.assertEqual(seen['audio'],bytes(i%251 for i in range(320)))
        self.assertEqual(out,['session [sess_1]','session [sess_1]','response_started [resp_1]','tool_ready {"city":"Paris"} [call_1] get_weather','response_done completed [resp_1]',
            'response_started [resp_2]','audio [item_speech] 2400 bytes','transcript Eighteen  [item_speech]','audio [item_speech] 2400 bytes','transcript degrees [item_speech]',
            'speech_started [item_user]','response_done cancelled [resp_2]','error nothing to cancel [evt_9]','speech_stopped [item_user]','text ok [item_text]',
            'input_transcript Thanks, stop. [item_user]','session sess_1 audio 4800 closed'])
    def test_invalid_messages_end_the_session(self):
        for bad,code in (({'type':'response.output_audio.delta','item_id':'i','delta':'***'},71),('not json',71)):
            def handler(c,stop):
                header,_=request(c);key=next(line.split(b':',1)[1].strip() for line in header.split(b'\r\n') if line.lower().startswith(b'sec-websocket-key:'))
                c.sendall(b'HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: '+base64.b64encode(hashlib.sha1(key+b'258EAFA5-E914-47DA-95CA-C5AB0DC85B11').digest())+b'\r\n\r\n')
                if isinstance(bad,str):c.sendall(frame(1,bad.encode()))
                else:send(c,bad)
                for _ in range(5):receive(c)
            with peer(handler) as port:self.assertEqual(run(self.binary,port).decode().splitlines()[-1],'session  audio 0 error %d'%code)

if __name__=='__main__':unittest.main()
