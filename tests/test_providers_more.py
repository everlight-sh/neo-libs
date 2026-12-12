"""The Anthropic Messages and chat-completions stream decoders against recorded
stream shapes, fed a byte at a time, and the continuation each builds."""
import json,unittest
from support import compile,run
from test_network import peer,request

def sse(events,named=True):
    out=b''
    for e in events:
        if isinstance(e,str):out+=('data: '+e+'\n\n').encode();continue
        out+=((('event: '+e['type']+'\n') if named else '')+'data: '+json.dumps(e)+'\n\n').encode()
    return out
def quoted(s):return json.dumps(s,ensure_ascii=False)
def ev(kind,text='',call='',name='',arguments=''):return '%s %s %s %s %s'%(kind,quoted(text),quoted(call),quoted(name),quoted(arguments))

MESSAGE=[
    {'type':'message_start','message':{'id':'msg_01','type':'message','role':'assistant','content':[],'model':'claude-opus-5-5','stop_reason':None}},
    {'type':'content_block_start','index':0,'content_block':{'type':'thinking','thinking':'','signature':''}},
    {'type':'ping'},
    {'type':'content_block_delta','index':0,'delta':{'type':'thinking_delta','thinking':'Need the forecast.'}},
    {'type':'content_block_delta','index':0,'delta':{'type':'signature_delta','signature':'c2lnbmVk'}},
    {'type':'content_block_stop','index':0},
    {'type':'content_block_start','index':1,'content_block':{'type':'redacted_thinking','data':'b3BhcXVl'}},
    {'type':'content_block_stop','index':1},
    {'type':'content_block_start','index':2,'content_block':{'type':'text','text':''}},
    {'type':'content_block_delta','index':2,'delta':{'type':'text_delta','text':'Let me '}},
    {'type':'content_block_delta','index':2,'delta':{'type':'text_delta','text':'check — “now”.'}},
    {'type':'content_block_stop','index':2},
    {'type':'content_block_start','index':3,'content_block':{'type':'tool_use','id':'toolu_01','name':'get_weather','input':{}}},
    {'type':'content_block_delta','index':3,'delta':{'type':'input_json_delta','partial_json':''}},
    {'type':'content_block_delta','index':3,'delta':{'type':'input_json_delta','partial_json':'{"location": "Pa'}},
    {'type':'content_block_delta','index':3,'delta':{'type':'input_json_delta','partial_json':'ris"}'}},
    {'type':'content_block_stop','index':3},
    {'type':'some_future_event','index':9},
    {'type':'message_delta','delta':{'stop_reason':'tool_use','stop_sequence':None},'usage':{'output_tokens':41}},
    {'type':'message_stop'},
]
ARGS='{"location": "Paris"}'

class ProviderDecoders(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.binary=compile('tests/providers_more.neo','providers-more')
    def decode(self,mode,stream):return run(self.binary,mode,data=stream).decode().splitlines()
    def test_messages_tool_turn(self):
        out=self.decode('messages',sse(MESSAGE))
        self.assertEqual(out[:-3],[ev('created'),ev('thinking','Need the forecast.'),ev('item_done'),ev('item_done'),ev('text','Let me '),ev('text','check — “now”.'),ev('item_done'),
            ev('tool_start','','toolu_01','get_weather'),ev('tool_delta','{"location": "Pa','toolu_01','get_weather','{"location": "Pa'),ev('tool_delta','ris"}','toolu_01','get_weather',ARGS),
            ev('item_done','','toolu_01','get_weather',ARGS),ev('tool_ready','','toolu_01','get_weather',ARGS),ev('completed','tool_use')])
        self.assertEqual(out[-3],'stop tool_use')
        sent=json.loads(out[-2][len('continue '):])
        self.assertEqual(sent,[{'role':'user','content':'What is the weather in Paris?'},
            {'role':'assistant','content':[{'type':'thinking','thinking':'Need the forecast.','signature':'c2lnbmVk'},{'type':'redacted_thinking','data':'b3BhcXVl'},
                {'type':'text','text':'Let me check — “now”.'},{'type':'tool_use','id':'toolu_01','name':'get_weather','input':{'location':'Paris'}}]},
            {'role':'user','content':[{'type':'tool_result','tool_use_id':'toolu_01','content':'18 C, clear'}]}])
        request=json.loads(out[-1][len('request '):])
        self.assertEqual(request,{'model':'claude-opus-5-5','max_tokens':64000,'stream':True,'system':'Be brief.','messages':sent[:1],
            'tools':[{'name':'get_weather','description':'Weather','eager_input_streaming':True,'input_schema':{'type':'object'}}],'thinking':{'type':'adaptive','display':'summarized'}})
    def test_messages_cut_off_tool_is_never_ready(self):
        for reason in ('max_tokens','refusal'):
            events=MESSAGE[:15]+[{'type':'content_block_delta','index':3,'delta':{'type':'input_json_delta','partial_json':'r"}'}},MESSAGE[16],
                {'type':'message_delta','delta':{'stop_reason':reason}},{'type':'message_stop'}]
            out=self.decode('messages',sse(events))
            self.assertNotIn('tool_ready',' '.join(out));self.assertIn(ev('completed',reason),out);self.assertIn('stop '+reason,out)
    def test_messages_rejects_bad_streams(self):
        bad=lambda events:[l for l in self.decode('messages',sse(events)) if l.startswith('error:')]
        self.assertEqual(bad(MESSAGE[1:])[0],'error:71 provider stream missing message_start')
        broken=MESSAGE[:15]+[{'type':'content_block_delta','index':3,'delta':{'type':'input_json_delta','partial_json':'ris"'}},MESSAGE[16]]
        self.assertEqual(bad(broken)[0],'error:71 tool input is not a JSON object')
        self.assertEqual(bad(MESSAGE[:12]+[{'type':'error','error':{'type':'overloaded_error','message':'busy'}}])[0],'error:5 provider error: overloaded_error')
        self.assertEqual(bad(MESSAGE[:11]+MESSAGE[18:])[0],'error:71 message ended with an open block or no stop reason')
        self.assertEqual(bad(MESSAGE+[MESSAGE[2]])[0],'error:71 event after the end of the message')
        self.assertEqual(bad(MESSAGE[:13]+[MESSAGE[12]])[0],'error:71 invalid content block start')
    def chunk(self,delta,finish=None,**extra):
        return json.dumps({'id':'chatcmpl-1','object':'chat.completion.chunk','model':'m','choices':[{'index':0,'delta':delta,'finish_reason':finish}],**extra})
    def test_chat_tool_turn(self):
        stream=[self.chunk({'role':'assistant','content':''}),self.chunk({'reasoning_content':'hm'}),self.chunk({'content':'Checking'}),self.chunk({'content':' both.'}),
            self.chunk({'tool_calls':[{'index':0,'id':'call_1','type':'function','function':{'name':'get_weather','arguments':''}}]}),
            self.chunk({'tool_calls':[{'index':0,'function':{'arguments':'{"location":'}}]}),
            self.chunk({'tool_calls':[{'index':0,'function':{'arguments':'"Paris"}'}},{'index':1,'id':'call_2','type':'function','function':{'name':'get_time','arguments':''}}]}),
            self.chunk({},'tool_calls'),json.dumps({'id':'chatcmpl-1','choices':[],'usage':{'total_tokens':9}}),'[DONE]']
        out=self.decode('chat',sse(stream));a='{"location":"Paris"}'
        self.assertEqual(out[:-3],[ev('created'),ev('thinking','hm'),ev('text','Checking'),ev('text',' both.'),ev('tool_start','','call_1','get_weather'),
            ev('tool_delta','{"location":','call_1','get_weather','{"location":'),ev('tool_delta','"Paris"}','call_1','get_weather',a),ev('tool_start','','call_2','get_time'),
            ev('tool_ready','','call_1','get_weather',a),ev('tool_ready','','call_2','get_time','{}'),ev('completed','tool_calls')])
        self.assertEqual(out[-3],'finish tool_calls')
        self.assertEqual(json.loads(out[-2][len('continue '):]),[{'role':'user','content':'What is the weather in Paris?'},
            {'role':'assistant','content':'Checking both.','tool_calls':[{'id':'call_1','type':'function','function':{'name':'get_weather','arguments':a}},{'id':'call_2','type':'function','function':{'name':'get_time','arguments':'{}'}}]},
            {'role':'tool','tool_call_id':'call_1','content':'18 C, clear'},{'role':'tool','tool_call_id':'call_2','content':'12:00'}])
        self.assertEqual(json.loads(out[-1][len('request '):]),{'model':'some-model','stream':True,'messages':[{'role':'user','content':'What is the weather in Paris?'}],'temperature':0})
    def test_chat_text_only_and_failures(self):
        out=self.decode('chat',sse([self.chunk({'role':'assistant','content':'Hi'}),self.chunk({},'stop'),'[DONE]']))
        self.assertEqual(out[:3],[ev('created'),ev('text','Hi'),ev('completed','stop')])
        self.assertEqual(json.loads(out[-2][len('continue '):])[1],{'role':'assistant','content':'Hi'})
        cut=[self.chunk({'tool_calls':[{'index':0,'id':'call_1','type':'function','function':{'name':'f','arguments':'{"a":'}}]}),self.chunk({},'length'),'[DONE]']
        out=self.decode('chat',sse(cut));self.assertNotIn('tool_ready',' '.join(out));self.assertIn(ev('completed','length'),out)
        bad=lambda events:[l for l in self.decode('chat',sse(events)) if l.startswith('error:')]
        self.assertEqual(bad([cut[0],self.chunk({},'tool_calls'),'[DONE]'])[0],'error:71 tool arguments are not a JSON object')
        self.assertEqual(bad([self.chunk({'content':'Hi'}),'[DONE]'])[0],'error:5 chat stream ended without a finish reason')
        self.assertEqual(bad([json.dumps({'error':{'message':'nope'}})])[0],'error:5 provider error')
        self.assertEqual(bad([self.chunk({'tool_calls':[{'index':0,'function':{'arguments':'{}'}}]})])[0],'error:71 invalid or excessive tool call')

class ProviderStreaming(unittest.TestCase):
    """The shared HTTP driver against a local peer: headers, body, and a stream cut short."""
    @classmethod
    def setUpClass(cls):cls.binary=compile('tests/provider_http.neo','provider-http')
    def serve(self,which,stream,check,kind=b'Content-Type: text/event-stream; charset=utf-8\r\n',hangs_up=False):
        def handler(c,stop):
            header,body=request(c);check(header,json.loads(body))
            try:
                c.sendall(b'HTTP/1.1 200 OK\r\n'+kind+b'Transfer-Encoding: chunked\r\nConnection: close\r\n\r\n')
                for i in range(0,len(stream),7):
                    part=stream[i:i+7];c.sendall(hex(len(part))[2:].encode()+b'\r\n'+part+b'\r\n')
                c.sendall(b'0\r\n\r\n')
            except OSError:
                # A client that rejects the answer hangs up before the stream ends.
                if not hangs_up:raise
        with peer(handler) as port:return run(self.binary,port,which).decode().strip()
    def test_messages_over_http(self):
        def check(header,body):
            self.assertTrue(header.startswith(b'POST /v1/messages HTTP/1.1'));lower=header.lower()
            for field in (b'x-api-key: test-key',b'anthropic-version: 2026-10-21',b'content-type: application/json'):self.assertIn(field,lower)
            self.assertEqual(body,{'model':'claude-opus-5-5','max_tokens':64000,'stream':True,'messages':[{'role':'user','content':'Hi'}]})
        events=[MESSAGE[0],MESSAGE[8],{'type':'content_block_delta','index':2,'delta':{'type':'text_delta','text':'Hello'}},MESSAGE[11],
            {'type':'message_delta','delta':{'stop_reason':'end_turn'}},{'type':'message_stop'}]
        self.assertEqual(self.serve(2,sse(events),check),'created text=Hello item_done completed=end_turn ok')
        self.assertEqual(self.serve(2,sse(events[:4]),check),'created text=Hello item_done error 5')
    def test_chat_over_http(self):
        def check(header,body):
            self.assertTrue(header.startswith(b'POST /v1/chat/completions HTTP/1.1'));self.assertIn(b'authorization: bearer test-key',header.lower())
            self.assertEqual(body,{'model':'some-model','stream':True,'messages':[{'role':'user','content':'Hi'}]})
        chunk=lambda delta,finish=None:json.dumps({'id':'c1','choices':[{'index':0,'delta':delta,'finish_reason':finish}]})
        self.assertEqual(self.serve(3,sse([chunk({'content':'Hello'}),chunk({},'stop'),'[DONE]']),check),'created text=Hello completed=stop ok')
        self.assertEqual(self.serve(3,sse([chunk({'content':'Hello'}),chunk({},'stop')]),check),'created text=Hello error 5')

    def test_chat_batch_preserves_events_before_error(self):
        def chunk(delta):
            return json.dumps({'id':'c1','choices':[{'index':0,'delta':delta,'finish_reason':None}]})
        stream=sse([chunk({'content':'A'}),chunk({'reasoning_content':'B','content':'C'}),chunk({}),'{invalid'])
        def handler(c,stop):
            request(c)
            c.sendall(b'HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nConnection: close\r\nContent-Length: '+
                      str(len(stream)).encode()+b'\r\n\r\n'+stream)
        with peer(handler) as port:
            self.assertEqual(run(self.binary,port,3).decode().strip(),'created text=A thinking=B text=C error 71')

    def test_benchmark_counts_content_bytes_only(self):
        binary=compile('tests/provider_bench.neo','provider-bench')
        def chunk(delta,finish=None):
            return json.dumps({'id':'c1','choices':[{'index':0,'delta':delta,'finish_reason':finish}]})
        stream=sse([chunk({'reasoning_content':'thinking'}),chunk({'content':'Hi 🌍'}),chunk({},'stop'),'[DONE]'])
        def handler(c,stop):
            request(c)
            c.sendall(b'HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nConnection: close\r\nContent-Length: '+
                      str(len(stream)).encode()+b'\r\n\r\n'+stream)
        with peer(handler) as port:
            self.assertEqual(run(binary,port,1,'close').strip(),str(len('Hi 🌍'.encode())).encode())

    def test_kept_connection_and_refusal_body(self):
        """Several requests on one connection, and a refusal whose body reaches the error."""
        chunk=lambda delta,finish=None:json.dumps({'id':'c1','choices':[{'index':0,'delta':delta,'finish_reason':finish}]})
        stream=sse([chunk({'content':'Hello'}),chunk({},'stop'),'[DONE]']);seen=[]
        def answers(plan):
            def handler(c,stop):
                for kind in plan:
                    header,body=request(c);seen.append(header.lower())
                    if kind=='stream':
                        c.sendall(b'HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nTransfer-Encoding: chunked\r\n\r\n')
                        for i in range(0,len(stream),7):
                            part=stream[i:i+7];c.sendall(hex(len(part))[2:].encode()+b'\r\n'+part+b'\r\n')
                        c.sendall(b'0\r\n\r\n')
                    elif kind=='refuse':
                        text=b'{"error":{"type":"rate_limit_error","message":"slow down"}}';c.sendall(b'HTTP/1.1 429 Too Many Requests\r\nContent-Type: application/json\r\nContent-Length: %d\r\n\r\n'%len(text)+text)
                    elif kind=='long':
                        text=b'x'*10000;c.sendall(b'HTTP/1.1 500 Internal Server Error\r\nContent-Length: %d\r\nConnection: close\r\n\r\n'%len(text)+text)
            return handler
        with peer(answers(['stream','stream','refuse','stream'])) as port:out=run(self.binary,port,3,4).decode().splitlines()
        self.assertEqual(out,['created text=Hello completed=stop ok reusable','created text=Hello completed=stop ok reusable',
            'error 429 provider rejected request or did not return SSE: {"error":{"type":"rate_limit_error","message":"slow down"}} reusable','created text=Hello completed=stop ok reusable'])
        self.assertEqual(len(seen),4)
        for header in seen:self.assertNotIn(b'connection: close',header)
        with peer(answers(['long'])) as port:out=run(self.binary,port,3,2).decode().splitlines()
        self.assertEqual(out,['error 500 provider rejected request or did not return SSE: '+'x'*4096+' closed'])
    def test_content_type(self):
        """A 200 stream with no Content-Type is read; one that names another type is rejected."""
        chunk=lambda delta,finish=None:json.dumps({'id':'c1','choices':[{'index':0,'delta':delta,'finish_reason':finish}]})
        stream=sse([chunk({'content':'Hello'}),chunk({},'stop'),'[DONE]']);check=lambda header,body:None
        self.assertEqual(self.serve(3,stream,check,b''),'created text=Hello completed=stop ok')
        self.assertEqual(self.serve(3,stream,check,b'Content-Type: TEXT/Event-Stream\r\n'),'created text=Hello completed=stop ok')
        self.assertEqual(self.serve(3,stream,check,b'Content-Type: application/json\r\n',True),'error 200')
        self.assertEqual(self.serve(3,stream,check,b'Content-Type: text/event-streams\r\n',True),'error 200')
        self.assertEqual(self.serve(1,stream,check,b'Content-Type: text/plain\r\n',True),'error 200')

if __name__=='__main__':unittest.main()
