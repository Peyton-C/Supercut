# Craft
What makes a mashup work, for the maker to read before planning one. [Lint](lint.md) enforces some of it. The rest is judgement, and the brief wins where the two disagree.

## Stems
Use the best source there is for each song, and listen to its stems alone before committing to it.

| Source, best first | Watch for |
| --- | --- |
| Multitrack files | Nothing lost, and lead and backing vocals come apart |
| Official stem files | Nothing, they are the real stems |
| Stems taken from games | Some are separated, and a few of those are unusable |
| Separation helped by an official instrumental or acapella | Light bleed |
| Separation from a Dolby Atmos mix | Often cleaner than stereo, but check the stems' levels against each other |
| Separation from a stereo mix | Bleed, worst in dense sections |

## The pair
A matching key and tempo is not enough. Try both directions, A's vocal on B's instrumental and B's on A's, and take the one that breathes on its own.

| Check | Why |
| --- | --- |
| Density | A dense, limited drop leaves a vocal no room in the middle. An open live band or acoustic bed does |
| Groove | A vocal that sits behind the beat fights a hard sixteenth-note grid |
| Fidelity | Cutting from a clean studio stem to a crushed one is heard as a fault unless something bridges it |
| Chords | Two songs in one key may still change chords at different rates. Rap rides over almost any loop in the key, while a sustained melody clashes. Reorder the backing's bars, thin its chords under the clash, or cut the section |

## Tempo
Within about 8%, run the mashup at the instrumental's tempo, so only the vocal is stretched. Further apart, meet in the middle. Forcing one song across 35% makes a rapper sound rushed or smears the drums.

Check the grid on the snares as well as the kicks, early, middle and late in the song. A syncopated kick can put a grid out by a sixteenth.

## Key
Never choose a shift from the key tags alone. A song's bass can sit a semitone off the target while its melody already fits, and shifting it pulls the melody out of key.

Measure how much of the vocal is in the instrumental's scale at each shift from -3 to +3, which `pcmusic.harmony` does, then audition the best two or three. A vocal and a bass borrowed from the same song may take different shifts, each as a source of its own with `like`.

## Roadmap
- Follow the vocal song's whole structure, verses to bridge to last chorus, and fit the instrumental to it. That makes a record rather than a loop.
- Show the idea in the first 8 to 16 bars. A fake-out may hold it back, but keep it short, and do not go back to the plain song after the reveal.
- Commit to blocks of 16 bars or whole sections. Switching every 4 or 8 bars resets the momentum each time.
- Aim for 2:30 to 3:30. A one-bar loop wears out sooner, so cut a repeated middle instead of stretching it.
- Keep verses and breakdowns 2 to 3 dB leaner, so the chorus has somewhere to go.
- End on the climax or just after it. A long epilogue deflates it.

## One owner
One song owns the groove, the low end and the lead instruments at a time, and one voice leads.

- Do not overlap lead or melodic instruments from both songs. Two leads fight unless they happen to fit together, which is rare; if one song's riff sits over the other's beat, mute the beat song's own leads or trade them in separate phrases.
- A signature riff is an event, not wallpaper. Mute it in dense verses and bring it back for turnarounds and climaxes.
- To lay one song's riff over the other's drums and bass, drop the riff's own drums and bass, high-pass it at 250 to 300 Hz and sit it under.
- Trade vocal phrases, or push the second voice onto Backing.
- Stay with two songs. A lyric that names a third is not a reason to cut to it. A cue of a few seconds at either end is plenty.

## Sampling
Do not invent sampling tricks when the raw stems already lock straight. Reach for one-shots and patterns when borrowing a drum kit, bass tone or synth timbre bridges the two songs better than placing stems alone.

- Drums, bass tones and neutral textures adapt freely to the other song's pattern. Iconic melodic riffs usually belong intact, as a quote, turnaround or climax.
- Only reprogram a recognizable lead instrument into the other song's notes when the new pattern is immediately recognizable on its own. Setting an iconic lead to a subtle part like a bassline leaves the listener recognizing the sound while hearing it play the wrong notes.
- Audition a re-sequenced part in 4 to 8 bars before building on it, and drop it if it sounds like a trick rather than the two songs locking.

## Joins
- Carry something across every cut between loud and quiet: a quiet bed, a one-bar fill, or a reverb or cymbal tail.
- Bridge two very different spaces, such as wide brass into a dry synth, with a throw, a fill or a sweep.
- Build a bridge from the sparsest motif the instrumental has. Where the vocal song stops and starts, play its hits with a pattern on the same beats, sent to Drum Throws to ring out.
- Vocals rarely start or end on the bar line. A pickup can start 0.3 bars early and a held note can run 0.85 bars over. Audition every splice for clipped words, stray half-words and tails that run into the next phrase.
- Fade pickups in over 15 to 30 ms, and throw the last beat or so of a belt or a scream.

## Levels
- A vocal often jumps 6 to 9 dB from verse to chorus where the instrumental jumps 3 or 4. Even it out with a `gain_curve` on its placement: verses up 2 to 3.5 dB, quiet bridge lines down 1.5 to 2, with `smooth_ms` at 120.
- Match two vocalists to each other. The drier or hotter one usually comes down 1 to 1.5 dB.
- Over a delicate bed, bring the vocal down 2 to 3 dB so it sits in the room.
- Set `master.target`, or the master stays as quiet as the mix left it. Use about -10 LUFS for pop and -8.7 for heavier material, and listen for a chorus that stops growing, which means it is too loud.
