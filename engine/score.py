"""Soft keys, brushed rhythm and bass. 30 beats at 120 bpm."""
import wave
import numpy as np

RATE = 48000


def compose(path):
    rng = np.random.default_rng(417)
    signal = np.zeros(RATE * 15)

    def add(start, samples):
        offset = round(start * RATE)
        if offset < len(signal):
            signal[offset:offset + len(samples)] += samples[:len(signal) - offset]

    def keys(start, midi, duration, level, bass=False):
        t = np.arange(int(duration * RATE)) / RATE
        phase = 2 * np.pi * 440 * 2 ** ((midi - 69) / 12) * t
        voice = np.sin(phase + .34 * np.exp(-5*t) * np.sin(2.001*phase))
        voice += .18 * np.sin(2*phase) + .085 * np.sin(3.002*phase)
        if not bass:
            voice += .14 * np.sin(4.01*phase) * np.exp(-9*t)
        env = (1-np.exp(-165*t)) * np.exp(-2.7*t/duration) * np.clip((duration-t)*12,0,1)
        add(start, voice * env * level)

    chords = [(41,[57,60,64,67]),(40,[55,59,62,67]),(38,[53,57,60,64]),
              (43,[53,57,59,62]),(36,[52,55,59,62])]
    for i,(low,chord) in enumerate(chords):
        a = i*3
        for j,note in enumerate(chord):
            keys(a+j*.039, note, 2.9, .125)
            keys(a+1.78+j*.021, note, 1.2, .064)
        keys(a,low,1.6,.28,True)
        keys(a+1.5,low+7,1.4,.19,True)
    melody=[(0,72),(.75,76),(1,79),(2.25,76),(2.5,72),(3.5,74),
            (4.25,71),(5,67),(6,69),(6.75,72),(7,76),(8,79),(8.75,76),
            (9.5,74),(10.25,69),(10.75,71),(11.5,74),(12,72),(13,67),(13.5,72)]
    for a,n in melody:
        keys(a,n,1.32,.15)
        keys(a+.365,n,.8,.032)
    for k in range(28):
        t = np.arange(14400)/RATE
        if not k%2:
            add(.5*k, .32*np.sin(2*np.pi*(49*t+2.6*(1-np.exp(-35*t))))*np.exp(-17*t))
        else:
            add(.5*k, rng.normal(0,.051,t.shape)*np.exp(-30*t))
        add(.5*k+.264,np.diff(rng.normal(0,.024,t.size))*np.exp(-48*t[:-1]))
    t = np.arange(signal.size)/RATE
    stereo = np.column_stack([signal+.13*np.roll(signal,13000),signal+.13*np.roll(signal,17000)])
    stereo *= (np.clip(t*90,0,1)*np.clip((15-t)*1.1,0,1))[:,None]
    with wave.open(str(path),'wb') as out:
        out.setparams((2,2,RATE,0,'NONE',''))
        out.writeframes((np.tanh(stereo*1.32)*29500).astype('<i2').tobytes())
