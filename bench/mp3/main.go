// Independent Go comparison programs. These libraries never link to Neo.
package main

import (
	"fmt"
	"io"
	"os"
	"runtime"
	"strconv"

	"github.com/ebitengine/purego"
	mp3 "github.com/hajimehoshi/go-mp3"
)

func check(err error) {
	if err != nil {
		panic(err)
	}
}
func number(i int) int { n, err := strconv.Atoi(os.Args[i]); check(err); return n }
func library(name string) func(any, string) {
	lib, e := purego.Dlopen(name, purego.RTLD_NOW|purego.RTLD_LOCAL)
	check(e)
	return func(f any, s string) { purego.RegisterLibFunc(f, lib, s) }
}
func output(b []byte) {
	if len(b) > 0 {
		_, e := os.Stdout.Write(b)
		check(e)
	}
}

func encode(chunk, hz, ch, rate, vbr int) {
	bind := library("libmp3lame.so.0")
	var init func() uintptr
	var close, setup func(uintptr) int32
	var stereo func(uintptr, *byte, int32, *byte, int32) int32
	var mono func(uintptr, *byte, *byte, int32, *byte, int32) int32
	var flush func(uintptr, *byte, int32) int32
	bind(&init, "lame_init")
	bind(&close, "lame_close")
	bind(&setup, "lame_init_params")
	bind(&stereo, "lame_encode_buffer_interleaved")
	bind(&mono, "lame_encode_buffer")
	bind(&flush, "lame_encode_flush")
	ctx := init()
	if ctx == 0 {
		panic("lame_init")
	}
	defer close(ctx)
	set := func(name string, n int) {
		var f func(uintptr, int32) int32
		bind(&f, "lame_set_"+name)
		if f(ctx, int32(n)) < 0 {
			panic(name)
		}
	}
	set("num_channels", ch)
	set("in_samplerate", hz)
	set("out_samplerate", hz)
	set("bWriteVbrTag", 0)
	if vbr != 0 {
		set("VBR", 4)
		set("VBR_q", 4)
	} else {
		set("brate", rate)
	}
	if setup(ctx) < 0 {
		panic("lame_init_params")
	}
	b := make([]byte, chunk)
	out := make([]byte, chunk+8000)
	for {
		n, err := io.ReadFull(os.Stdin, b)
		if err != nil && err != io.EOF && err != io.ErrUnexpectedEOF {
			panic(err)
		}
		if n == 0 {
			break
		}
		if n%(ch*2) != 0 {
			panic("partial sample")
		}
		var size int32
		if ch == 2 {
			size = stereo(ctx, &b[0], int32(n/4), &out[0], int32(len(out)))
		} else {
			size = mono(ctx, &b[0], &b[0], int32(n/2), &out[0], int32(len(out)))
		}
		output(out[:size])
	}
	output(out[:flush(ctx, &out[0], int32(len(out)))])
	runtime.KeepAlive(b)
}

// io.Reader hides Seek so go-mp3 doesn't pre-scan the input.
func decode(chunk, ch int) {
	dec, err := mp3.NewDecoder(struct{ io.Reader }{os.Stdin})
	check(err)
	b := make([]byte, chunk)
	for {
		n, err := dec.Read(b)
		if ch == 1 {
			if n%4 != 0 {
				panic("partial frame")
			}
			for i := 0; i < n; i += 4 {
				copy(b[i/2:i/2+2], b[i:i+2])
			}
			n /= 2
		}
		output(b[:n])
		if err == io.EOF {
			break
		}
		check(err)
	}
}

func native(chunk int) {
	bind := library("libmpg123.so.0")
	var init func() int32
	var create func(uintptr, *int32) uintptr
	var start func(uintptr) int32
	var feed func(uintptr, *byte, uintptr) int32
	var read func(uintptr, *byte, uintptr, *uintptr) int32
	var release func(uintptr)
	bind(&init, "mpg123_init")
	bind(&create, "mpg123_new")
	bind(&start, "mpg123_open_feed")
	bind(&feed, "mpg123_feed")
	bind(&read, "mpg123_read")
	bind(&release, "mpg123_delete")
	if init() != 0 {
		panic("mpg123_init")
	}
	var e int32
	h := create(0, &e)
	if h == 0 || start(h) != 0 {
		panic(e)
	}
	defer release(h)
	b := make([]byte, chunk)
	out := make([]byte, 65536)
	for {
		n, err := os.Stdin.Read(b)
		if n > 0 {
			if feed(h, &b[0], uintptr(n)) != 0 {
				panic("mpg123_feed")
			}
			for {
				var used uintptr
				code := read(h, &out[0], uintptr(len(out)), &used)
				output(out[:used])
				if code == -10 || code == -12 {
					break
				}
				if code != 0 && code != -11 {
					panic(code)
				}
			}
		}
		if err == io.EOF {
			break
		}
		check(err)
	}
}

func main() {
	switch os.Args[1] {
	case "enc":
		encode(number(2), number(3), number(4), number(5), number(6))
	case "dec":
		decode(number(2), number(4))
	case "native":
		native(number(2))
	default:
		panic(fmt.Sprint("unknown mode ", os.Args[1]))
	}
}
