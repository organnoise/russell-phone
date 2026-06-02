#pragma once
#include <AudioFileSource.h>
#include <math.h>
#include <stdlib.h>
#include <string.h>

// Generates a WAV-format audio stream in real time — no SD card files needed.
// Feed to AudioGeneratorWAV just like any other AudioFileSource.
class AudioFileSourceGenerator : public AudioFileSource {
public:
  enum Mode { TONE, WHITE_NOISE };

  AudioFileSourceGenerator(Mode mode, int freqHz = 1000, int durationSec = 300)
    : _mode(mode), _freq(freqHz), _sampleRate(22050),
      _totalSamples((uint32_t)durationSec * 22050),
      _samplesOut(0), _headerOut(0), _phase(0.0f) {
    buildHeader();
  }

  bool     open(const char*)      override { return true; }
  bool     seek(int32_t, int)     override { return false; }
  bool     close()                override { return true; }
  bool     isOpen()               override { return true; }
  bool     isError()                       { return false; }
  uint32_t getSize()              override { return 44 + _totalSamples * 2; }
  uint32_t getPos()               override { return _headerOut + _samplesOut * 2; }

  uint32_t read(void* data, uint32_t len) override {
    uint8_t* out = (uint8_t*)data;
    uint32_t written = 0;

    // WAV header first
    while (_headerOut < 44 && written < len)
      out[written++] = _header[_headerOut++];

    // PCM samples (16-bit little-endian)
    while (written + 1 < len && _samplesOut < _totalSamples) {
      int16_t s = nextSample();
      out[written]   =  s & 0xFF;
      out[written+1] = (s >> 8) & 0xFF;
      written += 2;
      _samplesOut++;
    }
    return written;
  }

private:
  Mode     _mode;
  int      _freq;
  int      _sampleRate;
  uint32_t _totalSamples;
  uint32_t _samplesOut;
  uint8_t  _headerOut;
  float    _phase;
  uint8_t  _header[44];

  int16_t nextSample() {
    if (_mode == WHITE_NOISE) {
      return (int16_t)((rand() % 65536 - 32768) / 5);  // ~20% amplitude
    }
    float s = sinf(_phase) * 16383.0f;  // 50% amplitude — safe for earpiece
    _phase += 2.0f * M_PI * _freq / _sampleRate;
    if (_phase >= 2.0f * M_PI) _phase -= 2.0f * M_PI;
    return (int16_t)s;
  }

  void buildHeader() {
    uint32_t dataSize  = _totalSamples * 2;
    uint32_t byteRate  = _sampleRate * 2;  // mono 16-bit
    memcpy(_header,      "RIFF", 4); w32(_header +  4, dataSize + 36);
    memcpy(_header +  8, "WAVE", 4);
    memcpy(_header + 12, "fmt ", 4); w32(_header + 16, 16);
    w16(_header + 20, 1);            // PCM
    w16(_header + 22, 1);            // mono
    w32(_header + 24, _sampleRate);
    w32(_header + 28, byteRate);
    w16(_header + 32, 2);            // block align
    w16(_header + 34, 16);           // bits per sample
    memcpy(_header + 36, "data", 4); w32(_header + 40, dataSize);
  }

  static void w32(uint8_t* p, uint32_t v) {
    p[0]=v;p[1]=v>>8;p[2]=v>>16;p[3]=v>>24;
  }
  static void w16(uint8_t* p, uint16_t v) {
    p[0]=v;p[1]=v>>8;
  }
};
