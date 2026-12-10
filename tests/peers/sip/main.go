// A SIP peer for interoperability tests, built on github.com/emiago/sipgo.
// peer server PORT: answers one call on 127.0.0.1:PORT (UDP) after a proxy digest challenge.
// peer client PORT: calls sip:neo@127.0.0.1:PORT, answers its challenge, sends DTMF by INFO, hangs up.
package main

import (
	"context"
	"fmt"
	"os"
	"strconv"
	"strings"
	"time"

	"github.com/emiago/sipgo"
	"github.com/emiago/sipgo/sip"
	"github.com/icholy/digest"
)

const answerSDP = "v=0\r\no=- 7 1 IN IP4 127.0.0.1\r\ns=-\r\nc=IN IP4 127.0.0.1\r\nt=0 0\r\nm=audio 42000 RTP/AVP 8 101\r\na=rtpmap:8 PCMA/8000\r\na=rtpmap:101 telephone-event/8000\r\na=fmtp:101 0-16\r\na=sendrecv\r\n"
const offerSDP = "v=0\r\no=- 9 1 IN IP4 127.0.0.1\r\ns=-\r\nc=IN IP4 127.0.0.1\r\nt=0 0\r\nm=audio 43000 RTP/AVP 9 0 8 101\r\na=rtpmap:9 G722/8000\r\na=rtpmap:0 PCMU/8000\r\na=rtpmap:8 PCMA/8000\r\na=rtpmap:101 telephone-event/8000\r\na=fmtp:101 0-16\r\na=sendrecv\r\n"

func main() {
	port, _ := strconv.Atoi(os.Args[2])
	ctx, cancel := context.WithTimeout(context.Background(), 20*time.Second)
	defer cancel()
	ua, err := sipgo.NewUA(sipgo.WithUserAgent("peer"))
	if err != nil {
		panic(err)
	}
	defer ua.Close()
	if os.Args[1] == "server" {
		server(ctx, cancel, ua, port)
	} else {
		client(ctx, ua, port)
	}
}

func server(ctx context.Context, cancel context.CancelFunc, ua *sipgo.UserAgent, port int) {
	srv, _ := sipgo.NewServer(ua)
	cli, _ := sipgo.NewClient(ua, sipgo.WithClientHostname("127.0.0.1"))
	dialogs := sipgo.NewDialogServerCache(cli, sip.ContactHeader{Address: sip.Uri{User: "peer", Host: "127.0.0.1", Port: port}})
	chal := digest.Challenge{Realm: "peer.example", Nonce: "f84f1cec41e6cbe5aea9c8e88d359", Opaque: "peer", Algorithm: "MD5", QOP: []string{"auth"}}
	srv.OnInvite(func(req *sip.Request, tx sip.ServerTransaction) {
		h := req.GetHeader("Proxy-Authorization")
		if h == nil {
			res := sip.NewResponseFromRequest(req, 407, "Proxy Authentication Required", nil)
			res.AppendHeader(sip.NewHeader("Proxy-Authenticate", chal.String()))
			tx.Respond(res)
			fmt.Println("challenged")
			return
		}
		cred, err := digest.ParseCredentials(h.Value())
		if err != nil {
			fmt.Println("bad credentials", err)
			tx.Respond(sip.NewResponseFromRequest(req, 400, "Bad Request", nil))
			return
		}
		want, _ := digest.Digest(&chal, digest.Options{Method: "INVITE", URI: cred.URI, Username: cred.Username, Password: "secret", Cnonce: cred.Cnonce, Count: cred.Nc})
		if want == nil || cred.Response != want.Response {
			fmt.Println("wrong response")
			tx.Respond(sip.NewResponseFromRequest(req, 403, "Forbidden", nil))
			return
		}
		fmt.Println("authorized", cred.Username, "offer", strings.Count(string(req.Body()), "a=rtpmap"))
		dlg, err := dialogs.ReadInvite(req, tx)
		if err != nil {
			fmt.Println("invite", err)
			return
		}
		dlg.Respond(180, "Ringing", nil)
		if err := dlg.RespondSDP([]byte(answerSDP)); err != nil {
			fmt.Println("answer", err)
			return
		}
		fmt.Println("answered")
	})
	srv.OnAck(func(req *sip.Request, tx sip.ServerTransaction) {
		if err := dialogs.ReadAck(req, tx); err != nil {
			fmt.Println("ack", err)
			return
		}
		fmt.Println("ack")
	})
	srv.OnInfo(func(req *sip.Request, tx sip.ServerTransaction) {
		fmt.Println("info", strings.ReplaceAll(strings.TrimSpace(string(req.Body())), "\r\n", " "))
		tx.Respond(sip.NewResponseFromRequest(req, 200, "OK", nil))
	})
	srv.OnBye(func(req *sip.Request, tx sip.ServerTransaction) {
		if err := dialogs.ReadBye(req, tx); err != nil {
			fmt.Println("bye", err)
			return
		}
		fmt.Println("bye")
		time.AfterFunc(300*time.Millisecond, cancel)
	})
	fmt.Println("listening")
	srv.ListenAndServe(ctx, "udp", "127.0.0.1:"+strconv.Itoa(port))
}

func client(ctx context.Context, ua *sipgo.UserAgent, port int) {
	cli, _ := sipgo.NewClient(ua, sipgo.WithClientHostname("127.0.0.1"))
	dialogs := sipgo.NewDialogClientCache(cli, sip.ContactHeader{Address: sip.Uri{User: "peer", Host: "127.0.0.1", Port: 5099}})
	dlg, err := dialogs.Invite(ctx, sip.Uri{User: "neo", Host: "127.0.0.1", Port: port}, []byte(offerSDP), sip.NewHeader("Content-Type", "application/sdp"))
	if err != nil {
		fmt.Println("invite", err)
		os.Exit(1)
	}
	defer dlg.Close()
	err = dlg.WaitAnswer(ctx, sipgo.AnswerOptions{Username: "peer", Password: "secret", OnResponse: func(res *sip.Response) error {
		fmt.Println("response", res.StatusCode)
		return nil
	}})
	if err != nil {
		fmt.Println("answer", err)
		os.Exit(1)
	}
	for _, line := range strings.Split(string(dlg.InviteResponse.Body()), "\r\n") {
		if strings.HasPrefix(line, "m=") {
			fmt.Println(line)
		}
	}
	if err := dlg.Ack(ctx); err != nil {
		fmt.Println("ack", err)
		os.Exit(1)
	}
	info := sip.NewRequest(sip.INFO, dlg.InviteResponse.Contact().Address)
	info.AppendHeader(sip.NewHeader("Content-Type", "application/dtmf-relay"))
	info.SetBody([]byte("Signal=7\r\nDuration=160\r\n"))
	res, err := dlg.Do(ctx, info)
	if err != nil {
		fmt.Println("info", err)
		os.Exit(1)
	}
	fmt.Println("info", res.StatusCode)
	if err := dlg.Bye(ctx); err != nil {
		fmt.Println("bye", err)
		os.Exit(1)
	}
	fmt.Println("bye done")
}
