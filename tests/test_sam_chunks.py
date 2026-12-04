import copy
import hashlib
import importlib.util
import json
import os
from contextlib import contextmanager
from pathlib import Path
import select
import shutil
import subprocess
import sys
import tempfile
import unittest

from support import requires
from unittest.mock import patch
import wave

import numpy as np

from harmonic_analysis.analysis import analyze, decode_audio
from harmonic_analysis import sam_chunks, sam_jobs
from harmonic_analysis.bundle import read_bundle
from harmonic_analysis.sam_chunks import (LEGACY_PRESENCE_BLEND, TEXT_REVISION, coordinates, load_plan, make_plan,
                                           overlap_metrics, presence_weights, stitch_presence,
                                           stitch_song, validate_plan, validate_song_metadata, validate_song_result, weights)
from harmonic_analysis.sam_jobs import (PRESENCE_MODEL, PRESENCE_REVISION, digest, load_job, new_directory,
                                        presence_record, presence_values, read_wave, save_pair, write_json)

PRESENCE = {'id': PRESENCE_MODEL, 'revision': PRESENCE_REVISION, 'frame_samples': 1920,
            'files_sha256': {'config.json': '1'*64, 'model.safetensors': '2'*64}}
from harmonic_analysis.source_features import build_source_bundle

ROOT = Path(__file__).resolve().parents[1]
WORKER = ROOT / 'workers/sam_audio/worker.py'
PLAYER = Path(os.environ.get('HARMONIC_PLAYER', ROOT / 'build/harmonic-player')).resolve()
spec = importlib.util.spec_from_file_location('sam_song_worker', WORKER)
worker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(worker)


class SongChunkTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        t = np.arange(7001, dtype=np.float32)
        self.samples = np.column_stack([0.4 * np.sin(t / 13), 0.4 * np.sin(t / 13)]).astype('<f4')
        self.source = {'path': '/synthetic.wav', 'sha256': 'a'*64,
                       'pcm_sha256': hashlib.sha256(self.samples.tobytes()).hexdigest(),
                       'sample_count': len(self.samples)}
        self.plan_path = make_plan(self.samples, self.source, self.root/'plan', chunk=2000, overlap=400,
                                   targets={'vocals':'man singing'})
        self.plan, _ = load_plan(self.plan_path)
        self.results = self.root/'chunks'
        self.session_loads = 0

    @contextmanager
    def fake_session(self, *args, **kwargs):
        self.session_loads += 1
        yield {'simulated': True}

    def fake_separate(self, job_path, destination, session, *, began, level=None, presence=None):
        job, samples = load_job(job_path)
        mono = samples.mean(axis=1)
        target = mono * 0.75 if level is None else np.full(len(mono), level, dtype=np.float32)
        residual = mono * 0.25
        with new_directory(destination) as temporary:
            pairs = {name: {**save_pair(temporary, name, target, residual, mono, padding_limit=0),
                             'description': description, 'elapsed_seconds': 0.01,
                             'peak_cuda_allocated_bytes':0, 'peak_cuda_reserved_bytes':0}
                     for name, description in job['targets'].items()}
            report = {k:copy.deepcopy(job[k]) for k in ('source','model','settings','seed','semantics',
                                                         'channel_reduction','anchors','start_sample','sample_count')}
            report['model']['files_sha256'] = {k:'b'*64 for k in ('config.json','checkpoint.pt','LICENSE')}
            report.update(schema_version=1,kind='harmonic.sam-audio-result.v1',job_sha256=digest(job_path),
                          sample_rate=48000,channels=1,codec_hop_samples=1920,
                          auxiliary_text_model={'id':'google-t5/t5-base','revision':TEXT_REVISION},
                          normalized_config_sha256='c'*64,worker_code_sha256=digest(WORKER),
                          worker_lock_sha256=digest(WORKER.with_name('uv.lock')),pairs=pairs,
                          elapsed_seconds=0.01,peak_host_rss_bytes=0,runtime={'simulated':True})
            report['run_binding_sha256'] = session['run_binding_sha256']
            if presence is not None:
                report['presence_model'] = PRESENCE
                for pair in pairs.values():
                    pair['presence'] = presence_record(np.full(-(-len(mono)//1920), presence(job['start_sample'])),
                                                       len(mono))
            write_json(temporary/'report.json',report)
        return destination/'report.json'

    def run_fake(self, separate=None, *, runtime=None):
        with patch.object(worker,'ready_state',return_value=runtime or {'simulated':True}), \
             patch.object(worker,'model_session',side_effect=self.fake_session), \
             patch.object(worker,'separate_job',side_effect=separate or self.fake_separate):
            return worker.run_song(self.plan_path,self.results)

    def test_coordinates_pcm_identity_and_unity_gain_for_short_and_uneven_tails(self):
        self.assertEqual(coordinates(2000,2000,400),[(0,2000)])
        self.assertEqual(coordinates(2001,2000,400),[(0,2000),(1600,401)])
        self.assertEqual(coordinates(100,2000,400),[(0,100)])
        for overlap in (0,-1,1000,1500):
            with self.assertRaises(ValueError): coordinates(7001,2000,overlap)
        total=np.zeros(len(self.samples))
        for i,e in enumerate(self.plan['chunks']):
            a,n=e['start_sample'],e['sample_count']
            total[a:a+n]+=weights(n,400,i==0,i==len(self.plan['chunks'])-1)
        np.testing.assert_allclose(total,1,rtol=0,atol=1e-15)
        self.run_fake()
        merged=stitch_song(self.plan_path,self.results,self.root/'merged')
        report=validate_song_result(self.plan_path,merged)
        np.testing.assert_allclose(read_wave(merged.parent/'vocals-target.wav'),self.samples.mean(axis=1)*.75,
                                   rtol=0,atol=3e-8)
        self.assertEqual(report['sample_count'],7001)
        self.assertEqual(report['pairs']['vocals']['target']['right_trim_samples'],0)
        self.assertEqual(len(validate_song_metadata(report)),len(self.plan['chunks']))
        # Merged output remains verifiable after individual chunk WAVs are discarded.
        shutil.rmtree(self.results)
        validate_song_result(self.plan_path,merged)

    def test_plan_validation_streams_pcm_and_checks_overlaps_and_full_hash(self):
        allocate = np.empty

        def bounded_allocation(shape, *args, **kwargs):
            self.assertNotEqual(shape,self.samples.shape,'validator allocated full-song PCM')
            return allocate(shape,*args,**kwargs)

        with patch.object(sam_chunks.np,'empty',side_effect=bounded_allocation):
            self.assertEqual(validate_plan(self.plan_path),self.plan)
        np.testing.assert_array_equal(load_plan(self.plan_path)[1],self.samples)

        job_path = self.plan_path.parent / self.plan['chunks'][1]['job']
        job, pcm = load_job(job_path)
        for position, problem in ((0,'overlapping source PCM'),(400,'full-song PCM checksum')):
            with self.subTest(problem=problem):
                changed = pcm.copy()
                changed[position,0] += 0.125
                wav_input = job_path.with_name('input.npy')
                np.save(wav_input,changed)
                job['input']['sha256'] = digest(wav_input)
                write_json(job_path,job)
                self.plan['chunks'][1]['sha256'] = digest(job_path)
                write_json(self.plan_path,self.plan)
                with self.assertRaisesRegex(ValueError,problem):
                    validate_plan(self.plan_path)

    def test_stitch_bounds_float64_accumulators_and_matches_whole_track_reference_bytes(self):
        rng = np.random.default_rng(2026)

        def variable(job, destination, session, **kwargs):
            data = rng.normal(0, 2, load_job(job)[0]['sample_count']).astype('<f4')
            data[::7] = -0.0
            return self.fake_separate(job, destination, session, level=data, **kwargs)

        self.run_fake(variable)
        reference = np.zeros(len(self.samples), dtype=np.float64)
        for index, entry in enumerate(self.plan['chunks']):
            start, count = entry['start_sample'], entry['sample_count']
            raw = read_wave(self.results / f'chunks/{index:06d}/vocals-target.wav')
            reference[start:start+count] += raw.astype(np.float64) * weights(
                count, 400, index == 0, index == len(self.plan['chunks']) - 1)
        expected = self.root / 'reference.wav'
        sam_jobs.save_wave(expected, reference.astype('<f4'))
        zeros, empty = np.zeros, np.empty

        def bounded_zeros(shape, *args, **kwargs):
            self.assertNotEqual(shape, len(self.samples), 'allocated a full-track accumulator')
            return zeros(shape, *args, **kwargs)

        def bounded_empty(shape, *args, **kwargs):
            self.assertNotEqual(shape, self.samples.shape, 'allocated full-track stereo PCM')
            return empty(shape, *args, **kwargs)

        with patch.object(sam_chunks.np, 'zeros', side_effect=bounded_zeros), \
             patch.object(sam_chunks.np, 'empty', side_effect=bounded_empty):
            result = stitch_song(self.plan_path, self.results, self.root / 'bounded')
            validate_song_result(self.plan_path, result)
        self.assertEqual((result.parent / 'vocals-target.wav').read_bytes(), expected.read_bytes())

    def test_stitch_rejects_malformed_completion_records_cleanly(self):
        self.run_fake()
        completed = self.results/'completed.json'
        for index, body in enumerate(('[]', '{}', '{"plan_sha256": 7}')):
            completed.write_text(body)
            with self.assertRaisesRegex(ValueError, 'Malformed run completion record'):
                stitch_song(self.plan_path, self.results, self.root/f'malformed-{index}')
            self.assertFalse((self.root/f'malformed-{index}').exists())

    def cli(self, *arguments):
        return subprocess.run([sys.executable, '-m', 'harmonic_analysis.sam_cli', *map(str, arguments)],
                              capture_output=True, text=True, timeout=60)

    def test_song_subcommands_through_the_command_line(self):
        inspected = self.cli('inspect-song', self.plan_path)
        self.assertEqual(inspected.returncode, 0, inspected.stderr)
        self.assertEqual(len(json.loads(inspected.stdout)['chunks']), len(self.plan['chunks']))
        self.run_fake()
        merged = self.root/'cli-merged'
        stitched = self.cli('stitch', self.plan_path, self.results, '--output', merged)
        self.assertEqual(stitched.returncode, 0, stitched.stderr)
        self.assertIn('Saved full-song separation', stitched.stdout)
        validated = self.cli('validate-song', self.plan_path, merged)
        self.assertEqual(validated.returncode, 0, validated.stderr)
        self.assertIn('Validated 1 full-song pairs', validated.stdout)
        again = self.cli('stitch', self.plan_path, self.results, '--output', merged)
        self.assertEqual(again.returncode, 1)
        self.assertIn('Output already exists', again.stderr)
        self.assertNotIn('Traceback', again.stderr)
        # Refused before any chunk is read: a missing results directory is never reached.
        with self.assertRaisesRegex(ValueError, 'Output already exists'):
            stitch_song(self.plan_path, self.root/'no-such-results', merged)

    @requires(shutil.which('ffmpeg'), 'Install FFmpeg')
    def test_prepare_song_defaults_to_singing_voice_in_20s_chunks_with_2s_overlap(self):
        audio = self.root/'song.wav'
        signal = (np.sin(np.arange(45*48000)*2*np.pi*220/48000)*12000).astype('<i2')
        with wave.open(str(audio), 'wb') as handle:
            handle.setnchannels(2); handle.setsampwidth(2); handle.setframerate(48000)
            handle.writeframes(np.column_stack([signal, signal]).tobytes())
        result = self.cli('prepare-song', audio, '--output', self.root/'default-plan')
        self.assertEqual(result.returncode, 0, result.stderr)
        plan, _ = load_plan(self.root/'default-plan')
        self.assertEqual((plan['chunk_samples'], plan['overlap_samples']), (20*48000, 2*48000))
        self.assertEqual(plan['targets'], {'vocals': 'singing voice', 'drums': 'drums playing',
                                           'bass': 'bass guitar playing'})
        self.assertEqual([chunk['start_sample'] for chunk in plan['chunks']], [0, 18*48000, 36*48000])
        explicit = self.cli('prepare-song', audio, '--output', self.root/'ten-plan', '--chunk-duration', '10')
        self.assertEqual(explicit.returncode, 0, explicit.stderr)
        self.assertEqual(load_plan(self.root/'ten-plan')[0]['chunk_samples'], 10*48000)

    def test_overlap_disagreement_is_zero_for_consistent_chunks_and_measures_level_steps(self):
        from harmonic_analysis.sam_chunks import overlap_disagreement
        self.run_fake()
        steady = overlap_disagreement(self.plan_path, self.results, 'vocals')
        self.assertEqual(len(steady['overlaps']), len(self.plan['chunks']) - 1)
        self.assertEqual((steady['overlap_seconds'], steady['window_seconds']), (400 / 48000, 400 / 48000))
        for row in steady['overlaps']:
            for band in ('bass', 'low_mid', 'vocal', 'high'):
                self.assertAlmostEqual(row[band], 0.0, places=9)
        with self.assertRaisesRegex(ValueError, "not in the plan"):
            overlap_disagreement(self.plan_path, self.results, 'drums')
        # Chunk 2 keeps a different share of the same audio: its overlaps show the step.
        stepped = self.root / 'stepped'
        shutil.copytree(self.results, stepped)
        folder = stepped / 'chunks/000002'
        report = json.loads((folder / 'report.json').read_text())
        target, residual = read_wave(folder / 'vocals-target.wav') * 0.5, read_wave(folder / 'vocals-residual.wav')
        scratch = self.root / 'rewrite'
        scratch.mkdir()
        pair = save_pair(scratch, 'vocals', target, residual, target + residual, padding_limit=0)
        shutil.copyfile(scratch / 'vocals-target.wav', folder / 'vocals-target.wav')
        report['pairs']['vocals']['target']['sha256'] = pair['target']['sha256']
        write_json(folder / 'report.json', report)
        rows = {row['index']: row for row in overlap_disagreement(self.plan_path, stepped, 'vocals')['overlaps']}
        bands = ('bass', 'low_mid', 'vocal', 'high')
        self.assertGreater(max(rows[2][b] for b in bands), 0.05)  # chunk 1 -> 2
        self.assertGreater(max(rows[3][b] for b in bands), 0.05)  # chunk 2 -> 3
        self.assertAlmostEqual(max(rows[1][b] for b in bands), 0.0, places=9)
        # A WAV that no longer matches its report is refused.
        (folder / 'vocals-residual.wav').write_bytes((folder / 'vocals-residual.wav').read_bytes()[:-4] + b'\0\0\0\0')
        with self.assertRaisesRegex(ValueError, "differs from its report"):
            overlap_disagreement(self.plan_path, stepped, 'vocals')

    def test_overlap_bleed_command_prints_summary_and_refuses_overwrite(self):
        self.run_fake()
        out = self.root / 'bleed.json'
        result = self.cli('overlap-bleed', self.plan_path, self.results, '--output', out)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('largest bass steps', result.stdout)
        self.assertEqual(json.loads(out.read_text())['target'], 'vocals')
        again = self.cli('overlap-bleed', self.plan_path, self.results, '--output', out)
        self.assertEqual(again.returncode, 1)
        self.assertIn('Refusing to overwrite', again.stderr)

    def test_target_arguments_must_be_distinct_name_description_pairs(self):
        for command in ('prepare', 'prepare-song'):
            for targets in (['vocals'], ['vocals=man singing', 'vocals=woman singing']):
                extra = [] if command == 'prepare-song' else ['--duration', '1']
                result = self.cli(command, self.root/'missing.wav', '--output', self.root/f'never-{command}',
                                  *extra, *[item for target in targets for item in ('--target', target)])
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn('distinct NAME=DESCRIPTION pair', result.stderr)
                self.assertNotIn('Traceback', result.stderr)
                self.assertFalse((self.root/f'never-{command}').exists())

    def test_stitch_preserves_single_chunk_and_one_sample_final_tail(self):
        for count in (100, 2000, 2001):
            with self.subTest(count=count):
                samples = self.samples[:count]
                source = {**self.source, 'sample_count':count,
                          'pcm_sha256':hashlib.sha256(samples.tobytes()).hexdigest()}
                self.plan_path = make_plan(samples, source, self.root / f'plan-{count}',
                                          chunk=2000, overlap=400, targets={'vocals':'man singing'})
                self.plan, _ = load_plan(self.plan_path)
                self.results = self.root / f'results-{count}'
                self.run_fake()
                result = stitch_song(self.plan_path, self.results, self.root / f'merged-{count}')
                np.testing.assert_array_equal(read_wave(result.parent / 'vocals-target.wav'),
                                              samples.mean(axis=1) * np.float32(.75))

    def test_stitch_rejects_non_unity_body_and_overlap_weights_before_publication(self):
        self.run_fake()
        for section in ('body', 'overlap'):
            with self.subTest(section=section):
                def changed_weights(count, overlap, first, last):
                    fade = weights(count, overlap, first, last)
                    if section == 'body':
                        fade[overlap:count-overlap] *= .9
                    elif not first:
                        fade[:overlap] *= .9
                    return fade

                output = self.root / section
                with patch.object(sam_chunks, 'weights', side_effect=changed_weights):
                    with self.assertRaisesRegex(ValueError, 'unity gain'):
                        stitch_song(self.plan_path, self.results, output)
                self.assertFalse(output.exists())

    def test_single_model_session_and_validated_resume_after_interruption(self):
        calls=0
        def interrupted(*args,**kwargs):
            nonlocal calls
            calls+=1
            if calls==3: raise RuntimeError('simulated interruption')
            return self.fake_separate(*args,**kwargs)
        with self.assertRaisesRegex(RuntimeError,'interruption'): self.run_fake(interrupted)
        self.assertFalse((self.results/'completed.json').exists())
        self.assertEqual(self.session_loads,1)
        path=self.run_fake()
        done=json.loads(path.read_text())
        self.assertEqual(done['reused_chunks'],2)
        self.assertEqual(self.session_loads,2)
        timing=done['timing_seconds']
        self.assertGreater(timing['model_setup'],0)
        self.assertGreater(timing['process_pending_chunks'],0)
        self.assertAlmostEqual(done['elapsed_seconds_through_validation'],sum(timing.values()))
        self.assertAlmostEqual(done['elapsed_seconds_this_invocation'],
                               timing['model_setup']+timing['process_pending_chunks']+timing['final_validation'])
        self.run_fake()
        self.assertEqual(self.session_loads,2)  # All results reused; do not load a model at all.
        history=json.loads(path.read_text())['invocations']
        self.assertEqual(len(history),2)
        self.assertEqual(history[0],done['invocations'][0])
        self.assertEqual(history[-1]['new_chunks'],0)
        cached=history[-1]['timing_seconds']
        self.assertEqual(cached['model_setup'],0)
        self.assertEqual(cached['process_pending_chunks'],0)
        self.assertGreater(cached['output_setup_reuse_scan_and_cleanup'],0)
        self.assertGreater(cached['final_validation'],0)
        self.assertAlmostEqual(history[-1]['elapsed_seconds_through_validation'],sum(cached.values()))
        wave_path=self.results/'chunks/000000/vocals-target.wav'
        wave_path.write_bytes(wave_path.read_bytes()+b'corrupt')
        with self.assertRaisesRegex(ValueError,'checksum'): self.run_fake()
        self.assertEqual(self.session_loads,2)

    def test_prompt_checkpoints_resume_only_unfinished_prompt_and_validate_hashes(self):
        from harmonic_analysis.sam_jobs import save_pair

        job_path = self.plan_path.parent / self.plan['chunks'][0]['job']
        job, samples = load_job(job_path)
        job['targets'] = {'vocals': 'man singing', 'drums': 'drums playing'}
        mono = samples.mean(axis=1, dtype=np.float32)
        checkpoint_dir = self.root / 'prompt-checkpoints'
        calls = []
        fail_drums = True

        def separate_prompt(name, description, destination):
            nonlocal fail_drums
            calls.append(name)
            if name == 'drums' and fail_drums:
                fail_drums = False
                raise RuntimeError('simulated CUDA out of memory')
            pair = save_pair(destination, name, mono * .75, mono * .25, mono, padding_limit=0)
            pair.update(description=description, elapsed_seconds=.1, real_time_factor=.1,
                        peak_cuda_allocated_bytes=10, peak_cuda_reserved_bytes=20)
            return pair

        with self.assertRaisesRegex(RuntimeError, 'out of memory'):
            worker.run_prompt_checkpoints(job, 'a' * 64, 'b' * 64, checkpoint_dir,
                                          mono, 1920, separate_prompt)
        self.assertTrue((checkpoint_dir / 'vocals' / 'checkpoint.json').is_file())
        pairs = worker.run_prompt_checkpoints(job, 'a' * 64, 'b' * 64, checkpoint_dir,
                                              mono, 1920, separate_prompt)
        self.assertEqual(calls, ['vocals', 'drums', 'drums'])
        self.assertEqual(set(pairs), {'vocals', 'drums'})
        with self.assertRaisesRegex(ValueError, 'Incompatible prompt checkpoint'):
            worker.run_prompt_checkpoints(job, 'a' * 64, 'c' * 64, checkpoint_dir,
                                          mono, 1920, separate_prompt)
        record_path = checkpoint_dir / 'vocals' / 'checkpoint.json'
        record = json.loads(record_path.read_text())
        record['pair']['description'] = 'different prompt'
        write_json(record_path, record)
        with self.assertRaisesRegex(ValueError, 'Incompatible prompt checkpoint'):
            worker.run_prompt_checkpoints(job, 'a' * 64, 'b' * 64, checkpoint_dir,
                                          mono, 1920, separate_prompt)
        record['pair']['description'] = 'man singing'
        write_json(record_path, record)
        vocals = checkpoint_dir / 'vocals' / 'vocals-target.wav'
        vocals.write_bytes(vocals.read_bytes() + b'corrupt')
        with self.assertRaisesRegex(ValueError, 'checksum'):
            worker.run_prompt_checkpoints(job, 'a' * 64, 'b' * 64, checkpoint_dir,
                                          mono, 1920, separate_prompt)

    def test_resume_rejects_changed_runtime_imported_code_and_chunk_binding(self):
        complete = json.loads(self.run_fake().read_text())
        with self.assertRaisesRegex(ValueError,'different plan/worker/runtime'):
            self.run_fake(runtime={'python':'3.11.99'})
        edited = self.root/'sam_jobs.py'
        edited.write_bytes(Path(sam_jobs.__file__).read_bytes()+b'\n# Change the imported source fingerprint.\n')
        with patch.object(sam_jobs,'__file__',str(edited)):
            with self.assertRaisesRegex(ValueError,'different plan/worker/runtime'):
                self.run_fake()
        chunk = self.results/'chunks/000000/report.json'
        report = json.loads(chunk.read_text())
        self.assertEqual(report['run_binding_sha256'],complete['run_binding_sha256'])
        report['run_binding_sha256'] = 'a'*64
        write_json(chunk,report)
        with self.assertRaisesRegex(ValueError,'incompatible provenance'):
            self.run_fake()
        self.assertEqual(self.session_loads,1)

    def test_song_output_lock_blocks_other_process_and_releases_after_kill(self):
        script = """
import runpy
import sys
from pathlib import Path

lock = runpy.run_path(sys.argv[1])["song_output_lock"]
with lock(Path(sys.argv[2])):
    print("locked", flush=True)
    sys.stdin.read()
"""
        alias = self.root / 'alias'
        alias.symlink_to(self.results.parent, target_is_directory=True)
        with subprocess.Popen([sys.executable,'-c',script,str(WORKER),str(self.results)],
                              stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE) as owner:
            try:
                self.assertTrue(select.select([owner.stdout],[],[],10)[0], 'Lock holder timed out')
                self.assertEqual(owner.stdout.readline(), b'locked\n')
                with patch.object(worker,'ready_state') as preflight:
                    with self.assertRaisesRegex(ValueError,'Another SAM worker'):
                        worker.run_song(self.plan_path,alias/self.results.name)
                    preflight.assert_not_called()
                self.assertFalse(self.results.exists())
            finally:
                owner.kill()
                owner.communicate(timeout=10)
        done = json.loads(self.run_fake().read_text())
        self.assertEqual(done['new_chunks'],len(self.plan['chunks']))
        self.assertEqual(json.loads(self.run_fake().read_text())['new_chunks'],0)

    def test_resume_cleans_only_known_scratch_and_keeps_published_chunks(self):
        def interrupted(job, destination, session, *, began):
            if destination.name == '000001':
                scratch = Path(tempfile.mkdtemp(prefix='.000001-', dir=destination.parent))
                (scratch/'vocals-target.wav').write_bytes(b'partial waveform')
                raise RuntimeError('simulated abrupt exit without staging cleanup')
            return self.fake_separate(job,destination,session,began=began)

        with self.assertRaisesRegex(RuntimeError,'abrupt exit'):
            self.run_fake(interrupted)
        chunk_dir = self.results/'chunks'
        abandoned, = chunk_dir.glob('.000001-*')
        first_wave = chunk_dir/'000000/vocals-target.wav'
        first_hash = digest(first_wave)
        completion_scratch = self.results/'.completed.json.tmp'
        completion_scratch.write_text('{"incomplete":')
        unknown = chunk_dir/'.000001-abcd1234'
        unknown.mkdir()
        (unknown/'notes.txt').write_text('keep')
        prompt_root = chunk_dir/'.000001-prompts'
        partial_prompt = prompt_root/'.vocals-abcdefgh'
        partial_prompt.mkdir(parents=True)
        (partial_prompt/'vocals-target.wav').write_bytes(b'partial prompt')
        outside = self.root/'outside'
        outside.mkdir()
        external_file = outside/'vocals-target.wav'
        external_file.write_text('keep')
        link = chunk_dir/'.000002-abcd1234'
        link.symlink_to(outside, target_is_directory=True)

        binding = self.results/'run.json'
        original = binding.read_text()
        binding.write_text('{}')
        with self.assertRaisesRegex(ValueError,'different plan/worker'):
            self.run_fake()
        self.assertTrue(abandoned.is_dir())
        self.assertTrue(completion_scratch.is_file())
        binding.write_text(original)

        summary = json.loads(self.run_fake().read_text())
        self.assertEqual(summary['reused_chunks'],1)
        self.assertEqual(digest(first_wave),first_hash)
        self.assertFalse(abandoned.exists())
        self.assertFalse(partial_prompt.exists())
        self.assertFalse(completion_scratch.exists())
        self.assertEqual((unknown/'notes.txt').read_text(),'keep')
        self.assertTrue(link.is_symlink())
        self.assertEqual(external_file.read_text(),'keep')

    def test_crossfade_smooths_known_level_disagreement_without_normalization(self):
        def stepped(job,destination,session,**kwargs):
            index=int(destination.name)
            return self.fake_separate(job,destination,session,level=float(index+1),**kwargs)
        self.run_fake(stepped)
        path=stitch_song(self.plan_path,self.results,self.root/'merged')
        report=validate_song_result(self.plan_path,path)
        target=read_wave(path.parent/'vocals-target.wav')
        self.assertEqual(target[0],1)
        self.assertEqual(target[-1],len(self.plan['chunks']))
        for boundary in report['boundaries']:
            if boundary['role']=='target':
                self.assertEqual(boundary['midpoint_hard_splice_step'],1)
                self.assertLess(boundary['blended_midpoint_step'],0.01)
        self.assertIsNone(overlap_metrics(np.zeros(400),np.zeros(400))['cross_correlation_peak_lag_samples'])
        self.assertGreater(report['pairs']['vocals']['target']['peak'],1)

    def test_corrupt_plans_auxiliary_mismatch_and_retained_provenance_are_rejected(self):
        changed=copy.deepcopy(self.plan)
        changed['chunks'][1]['start_sample']+=1
        write_json(self.plan_path,changed)
        with self.assertRaisesRegex(ValueError,'coordinates'): load_plan(self.plan_path)
        write_json(self.plan_path,self.plan)
        self.run_fake()
        child=self.results/'chunks/000001/report.json'
        original=child.read_text()
        report=json.loads(original)
        report['auxiliary_text_model']['revision']='e'*40
        write_json(child,report)
        with self.assertRaisesRegex(ValueError,'different models'): stitch_song(self.plan_path,self.results,self.root/'bad')
        self.assertFalse((self.root/'bad').exists())
        child.write_text(original)
        merged=stitch_song(self.plan_path,self.results,self.root/'merged')
        report=json.loads(merged.read_text())
        report['chunking']['chunks'][0]['report_json']+='\n'
        write_json(merged,report)
        with self.assertRaisesRegex(ValueError,'checksum'): validate_song_result(self.plan_path,merged)

    @requires(shutil.which('ffmpeg') and PLAYER.is_file(),'Build the native player and install FFmpeg')
    def test_full_song_feature_bundle_native_reading_and_no_internal_window_padding(self):
        audio=self.root/'source.wav'
        signal=(np.sin(np.arange(96000)*2*np.pi*220/48000)*12000).astype('<i2')
        with wave.open(str(audio),'wb') as handle:
            handle.setnchannels(2);handle.setsampwidth(2);handle.setframerate(48000)
            handle.writeframes(np.column_stack([signal,signal]).tobytes())
        mix=analyze(audio,self.root/'mix')
        manifest=json.loads(mix.read_text())
        full=decode_audio(audio)
        self.plan_path=make_plan(full,{**manifest['source'],'sample_count':len(full)},self.root/'full-plan',
                                 chunk=24000,overlap=4800,targets={'vocals':'man singing'})
        self.plan,_=load_plan(self.plan_path)
        self.run_fake()
        merged=stitch_song(self.plan_path,self.results,self.root/'merged')
        bundle=build_source_bundle(mix,self.plan_path,merged,self.root/'features')
        read_bundle(bundle,digest(audio))
        renamed=self.plan_path.with_name('my-session.json')
        self.plan_path.rename(renamed)
        other=self.root/'renamed-features'
        result=subprocess.run([sys.executable,'-m','harmonic_analysis.sam_cli','features',
                               str(mix),str(renamed),str(merged),'--output',str(other)],
                              capture_output=True,text=True,timeout=20)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(digest(other/'sam-vocals-target.arrow'),digest(bundle.parent/'sam-vocals-target.arrow'))
        inspect=subprocess.run([str(PLAYER),str(bundle),'--inspect','--start','0.5'],capture_output=True,text=True,timeout=20)
        self.assertEqual(inspect.returncode,0,inspect.stderr)
        data=json.loads(next(line for line in inspect.stdout.splitlines() if line.startswith('{')))
        expected=np.sqrt(np.mean((full[24000-2048:24000+2048].mean(axis=1).astype(np.float64)*.75)**2))
        self.assertAlmostEqual(data['source_features'][0]['rms'],expected,places=7)

        retained=bundle.parent/'sam-report.json'
        original_report=json.loads(retained.read_text())
        original_bundle=json.loads(bundle.read_text())
        for fault in ('missing index', 'invalid job hash', 'different run binding', 'missing trim', 'negative peak',
                      'invalid worker hash', 'invalid auxiliary revision', 'invalid model hash',
                      'invalid codec hop', 'inconsistent prompt'):
            with self.subTest(fault=fault):
                report=copy.deepcopy(original_report)
                item=report['chunking']['chunks'][0]
                if fault == 'missing index':
                    del item['index']
                elif fault == 'invalid worker hash':
                    report['worker_code_sha256'] = 'invalid'
                elif fault == 'invalid auxiliary revision':
                    report['auxiliary_text_model']['revision'] = 'not-a-revision'
                elif fault == 'invalid model hash':
                    report['model']['files_sha256']['checkpoint.pt'] = 'invalid'
                elif fault == 'invalid codec hop':
                    report['codec_hop_samples'] = 0
                else:
                    child=json.loads(item['report_json'])
                    if fault == 'invalid job hash':
                        child['job_sha256']=item['job_sha256']='invalid'
                    elif fault == 'different run binding':
                        child['run_binding_sha256']='a'*64
                    elif fault == 'inconsistent prompt':
                        child['pairs']['vocals']['description'] = 'different prompt'
                    else:
                        wav = child['pairs']['vocals']['target']
                        if fault == 'missing trim':
                            del wav['right_trim_samples']
                        else:
                            wav['peak'] = -1
                    item['report_json']=json.dumps(child)
                    item['report_sha256']=hashlib.sha256(item['report_json'].encode()).hexdigest()
                write_json(retained,report)
                original_bundle['separation']['sha256']=digest(retained)
                write_json(bundle,original_bundle)
                with self.assertRaises(ValueError):
                    read_bundle(bundle,digest(audio))
                rejected=subprocess.run([str(PLAYER),str(bundle),'--inspect'],capture_output=True,text=True,timeout=20)
                self.assertNotEqual(rejected.returncode,0)


    # Presence: chunks of 2000 samples start off the 1920-sample grid (0, 1600, 3200, 4800, 6400).
    def level(self, start):
        return np.float32(start / 8000)

    def separate(self, *args, **kwargs):
        return self.fake_separate(*args, presence=self.level, **kwargs)

    def test_presence_crossfades_on_the_song_grid_and_is_rechecked_from_chunks(self):
        self.run_fake(self.separate)
        merged = stitch_song(self.plan_path, self.results, self.root/'merged')
        report = validate_song_result(self.plan_path, merged)
        values = presence_values(report['pairs']['vocals']['presence'], 7001)
        self.assertEqual(len(values), 4)  # ceil(7001 / 1920); centers 960, 2880, 4800, 6720
        self.assertEqual(values[0], self.level(0))
        self.assertEqual(values[1], self.level(1600))
        self.assertEqual(report['chunking']['presence_blend'], 'midpoint_switch_v1')
        # Overlap 400 samples: the earlier chunk until 100, a 200-sample ramp, the later chunk from 300.
        fade = presence_weights(2000, 400, False, False)[0]  # chunk 3's first sample: still the earlier chunk
        self.assertEqual(fade, 0)
        self.assertAlmostEqual(float(values[2]), self.level(3200), places=6)
        tail = presence_weights(601, 400, False, True)[320]
        self.assertEqual(tail, 1)
        self.assertAlmostEqual(float(values[3]), self.level(6400), places=6)
        ramp = presence_weights(2000, 400, False, False)
        np.testing.assert_array_equal(ramp[-400:], 1 - ramp[:400])  # Complementary with the next chunk's head.
        self.assertTrue((ramp[:100] == 0).all() and (ramp[300:400] == 1).all() and (np.diff(ramp[:400]) >= 0).all())

        # Songs stitched before the switch record no presence_blend and keep the waveform crossfade.
        original = merged.read_text()
        legacy = json.loads(original)
        del legacy['chunking']['presence_blend']
        chunks = [json.loads(item['report_json']) for item in legacy['chunking']['chunks']]
        points = coordinates(7001, 2000, 400)
        legacy['pairs']['vocals']['presence'] = stitch_presence(chunks, points, 400, 'vocals', 7001, LEGACY_PRESENCE_BLEND)
        write_json(merged, legacy)
        old = presence_values(validate_song_result(self.plan_path, merged)['pairs']['vocals']['presence'], 7001)
        fade = weights(2000, 400, False, False)[0]
        self.assertAlmostEqual(float(old[2]), (1 - fade) * self.level(3200) + fade * self.level(4800), places=6)
        for blend in ('half_cosine_complementary_v1', 'cosine_v9'):
            legacy['chunking']['presence_blend'] = blend
            write_json(merged, legacy)
            with self.assertRaisesRegex(ValueError, 'unsupported presence blend'):
                validate_song_result(self.plan_path, merged)
        changed = json.loads(json.dumps(legacy))
        changed['chunking']['presence_blend'] = 'midpoint_switch_v1'
        with self.assertRaisesRegex(ValueError, 'merged presence differs'):
            write_json(merged, changed)
            validate_song_result(self.plan_path, merged)
        merged.write_text(original)

        changed = json.loads(merged.read_text())
        changed['pairs']['vocals']['presence'] = presence_record(np.zeros(4), 7001)
        write_json(merged, changed)
        with self.assertRaisesRegex(ValueError, 'merged presence differs'):
            validate_song_result(self.plan_path, merged)
        del changed['pairs']['vocals']['presence']
        del changed['presence_model']
        write_json(merged, changed)
        with self.assertRaisesRegex(ValueError, 'dropped chunk presence|inconsistent chunk report'):
            validate_song_result(self.plan_path, merged)

    @requires(shutil.which('ffmpeg') and PLAYER.is_file(),'Build the native player and install FFmpeg')
    def test_full_song_presence_bundle_and_retained_chunk_presence_provenance(self):
        audio=self.root/'source.wav'
        signal=(np.sin(np.arange(96000)*2*np.pi*220/48000)*12000).astype('<i2')
        with wave.open(str(audio),'wb') as handle:
            handle.setnchannels(2);handle.setsampwidth(2);handle.setframerate(48000)
            handle.writeframes(np.column_stack([signal,signal]).tobytes())
        mix=analyze(audio,self.root/'mix')
        full=decode_audio(audio)
        self.plan_path=make_plan(full,{**json.loads(mix.read_text())['source'],'sample_count':len(full)},
                                 self.root/'full-plan',chunk=24000,overlap=4800,targets={'vocals':'man singing'})
        self.plan,_=load_plan(self.plan_path)
        self.level=lambda start: np.float32(start/96000)
        self.run_fake(self.separate)
        merged=stitch_song(self.plan_path,self.results,self.root/'merged')
        bundle=build_source_bundle(mix,self.plan_path,merged,self.root/'features')
        manifest=read_bundle(bundle,digest(audio))
        self.assertEqual([s['role'] for s in manifest['streams'][1:]],['target','residual','presence'])
        inspect=subprocess.run([str(PLAYER),str(bundle),'--inspect','--start','1.0'],capture_output=True,text=True,timeout=20)
        self.assertEqual(inspect.returncode,0,inspect.stderr)
        data=json.loads(next(line for line in inspect.stdout.splitlines() if line.startswith('{')))
        # Sample 48000 lies in frame 25 (center 48960), inside chunk 2's body (starts at 38400).
        self.assertAlmostEqual(data['source_features'][0]['presence'],38400/96000,places=6)
        retained=bundle.parent/'sam-report.json'
        report=json.loads(retained.read_text())
        self.assertEqual(report['chunking']['presence_blend'],'midpoint_switch_v1')
        unknown=json.loads(json.dumps(report))
        unknown['chunking']['presence_blend']='cosine_v9'
        write_json(retained,unknown)
        bundle_manifest=json.loads(bundle.read_text())
        bundle_manifest['separation']['sha256']=digest(retained)
        write_json(bundle,bundle_manifest)
        with self.assertRaisesRegex(ValueError,'unsupported presence blend'):
            read_bundle(bundle,digest(audio))
        rejected=subprocess.run([str(PLAYER),str(bundle),'--inspect'],capture_output=True,text=True,timeout=20)
        self.assertIn('unsupported full-song overlap policy',rejected.stderr)
        item=report['chunking']['chunks'][1]
        child=json.loads(item['report_json'])
        child['presence_model']['files_sha256']['config.json']='3'*64
        item['report_json']=json.dumps(child)
        item['report_sha256']=hashlib.sha256(item['report_json'].encode()).hexdigest()
        write_json(retained,report)
        bundle_manifest=json.loads(bundle.read_text())
        bundle_manifest['separation']['sha256']=digest(retained)
        write_json(bundle,bundle_manifest)
        with self.assertRaises(ValueError):
            read_bundle(bundle,digest(audio))
        rejected=subprocess.run([str(PLAYER),str(bundle),'--inspect'],capture_output=True,text=True,timeout=20)
        self.assertIn('retained chunk presence model',rejected.stderr)

    def test_mixed_measured_and_unmeasured_chunks_are_rejected(self):
        self.run_fake(self.separate)
        child = self.results/'chunks/000002/report.json'
        report = json.loads(child.read_text())
        del report['presence_model']
        del report['pairs']['vocals']['presence']
        write_json(child, report)
        with self.assertRaisesRegex(ValueError, 'different models'):
            stitch_song(self.plan_path, self.results, self.root/'bad')
        self.assertFalse((self.root/'bad').exists())

    def test_unmeasured_song_stitches_with_presence_unknown(self):
        self.run_fake()
        report = json.loads(stitch_song(self.plan_path, self.results, self.root/'merged').read_text())
        self.assertNotIn('presence_model', report)
        self.assertNotIn('presence', report['pairs']['vocals'])


class ExcerptRunRevisionTests(unittest.TestCase):
    def run_excerpt(self, **options):
        captured = {}

        @contextmanager
        def session(job, state, text_revision):
            captured['text_revision'] = text_revision
            yield 'session'

        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)/'result'
            with patch.object(worker, 'ready_state', return_value={'simulated': True}), \
                 patch.object(sam_jobs, 'load_job', return_value=({'model': {}}, 'a' * 64)), \
                 patch.object(worker, 'model_session', side_effect=session), \
                 patch.object(worker, 'separate_job', return_value=output/'separation.json'):
                worker.run(Path(directory)/'job.json', output, **options)
        return captured['text_revision']

    def test_excerpt_run_pins_song_plan_text_revision_by_default(self):
        self.assertEqual(self.run_excerpt(), TEXT_REVISION)

    def test_excerpt_run_keeps_explicit_text_revision(self):
        self.assertEqual(self.run_excerpt(text_revision='f' * 40), 'f' * 40)


class PromptScratchCleanupTests(unittest.TestCase):
    def test_pending_chunk_prompt_scratch_with_underscore_suffix_is_removed(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            prompt_root = output/'chunks'/'.000001-prompts'
            # mkdtemp suffixes use [a-z0-9_]; every form must be recognized.
            scratch = [prompt_root/'.vocals-abcdefgh', prompt_root/'.vocals-ab_cd_ef',
                       prompt_root/'.drums-________']
            for path in scratch:
                path.mkdir(parents=True)
                (path/f"{path.name[1:].split('-')[0]}-target.wav").write_bytes(b'partial prompt')
            finished = prompt_root/'vocals'
            finished.mkdir()
            (finished/'vocals-target.wav').write_bytes(b'kept checkpoint')
            removed = worker.clean_song_scratch(output, {'000001'}, {'vocals', 'drums'}, {'000001'})
            self.assertEqual(removed, len(scratch))
            self.assertFalse(any(path.exists() for path in scratch))
            self.assertTrue((finished/'vocals-target.wav').is_file())
