// Independent SCTP and DCEP peer. A length prefix preserves datagrams
// over the test harness pipes in place of a DTLS association.
package main

import (
	"encoding/binary"
	"io"
	"net"
	"os"
	"sync"
	"time"

	"github.com/pion/datachannel"
	"github.com/pion/logging"
	"github.com/pion/sctp"
)

type conn struct{ mu sync.Mutex }

func (*conn) Read(p []byte) (int, error) {
	var n uint16
	if err := binary.Read(os.Stdin, binary.BigEndian, &n); err != nil {
		return 0, err
	}
	if int(n) > len(p) {
		return 0, io.ErrShortBuffer
	}
	return io.ReadFull(os.Stdin, p[:n])
}
func (c *conn) Write(p []byte) (int, error) {
	c.mu.Lock()
	defer c.mu.Unlock()
	if err := binary.Write(os.Stdout, binary.BigEndian, uint16(len(p))); err != nil {
		return 0, err
	}
	return os.Stdout.Write(p)
}
func (*conn) LocalAddr() net.Addr              { return &net.UDPAddr{Port: 5000} }
func (*conn) RemoteAddr() net.Addr             { return &net.UDPAddr{Port: 5000} }
func (*conn) SetDeadline(time.Time) error      { return nil }
func (*conn) SetReadDeadline(time.Time) error  { return nil }
func (*conn) SetWriteDeadline(time.Time) error { return nil }
func (*conn) Close() error                     { return nil }
func main() {
	log := logging.NewDefaultLoggerFactory()
	a, err := sctp.Server(sctp.Config{NetConn: &conn{}, LoggerFactory: log})
	if err != nil {
		panic(err)
	}
	d, err := datachannel.Accept(a, &datachannel.Config{LoggerFactory: log})
	if err != nil {
		panic(err)
	}
	if d.Label != "neo" {
		panic("unexpected label")
	}
	buf := make([]byte, 1024)
	n, text, err := d.ReadDataChannel(buf)
	if err != nil || !text || string(buf[:n]) != "hello" {
		panic("expected text")
	}
	if _, err = d.WriteDataChannel([]byte("world"), true); err != nil {
		panic(err)
	}
	n, text, err = d.ReadDataChannel(buf)
	if err != nil || text || string(buf[:n]) != "\x00\xff" {
		panic("expected binary")
	}
	if _, err = d.WriteDataChannel([]byte{0xff, 0}, false); err != nil {
		panic(err)
	}
	time.Sleep(time.Second)
}
