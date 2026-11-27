import argparse
import errno
import importlib.util
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

spec = importlib.util.spec_from_file_location('dev', Path(__file__).resolve().parents[1] / 'dev.py')
dev = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dev)


class RunnerTests(unittest.TestCase):
    def test_razorpay_opt_in_imports_only_test_checkout_credentials(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {}, clear=True):
            config = Path(directory) / 'payment.env'
            config.write_text(
                'RAZORPAY_KEY_ID=rzp_test_fixture\nRAZORPAY_KEY_SECRET=fixture-secret\n'
                'RAZORPAY_WEBHOOK_SECRET=fixture-webhook\nRAZORPAY_X_KEY_SECRET=never-import\n'
                'DB_PASSWORD=never-import\nAWS_SECRET_ACCESS_KEY=never-import\n'
            )
            env = dev.environment('demo', 8088, razorpay_test_config=config)
            self.assertEqual(env['RAZORPAY_KEY_ID'], 'rzp_test_fixture')
            self.assertEqual(env['RAZORPAY_KEY_SECRET'], 'fixture-secret')
            self.assertEqual(env['RAZORPAY_WEBHOOK_SECRET'], 'fixture-webhook')
            self.assertEqual(env['FAMSCRIBE_DEMO_RAZORPAY_ENABLED'], '1')
            for key in ('DB_PASSWORD', 'AWS_SECRET_ACCESS_KEY', 'RAZORPAY_X_KEY_SECRET'):
                self.assertNotIn(key, env)
            with self.assertRaisesRegex(RuntimeError, 'isolated demo'):
                dev.environment('project', 8088, razorpay_test_config=config)

    def test_razorpay_live_or_missing_keys_are_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / 'payment.env'
            with self.assertRaisesRegex(RuntimeError, 'not found'):
                dev.environment('demo', 8088, razorpay_test_config=config)
            for key_id in ('rzp_live_fixture', 'invalid'):
                config.write_text(f'RAZORPAY_KEY_ID={key_id}\nRAZORPAY_KEY_SECRET=fixture-secret\n')
                with self.assertRaisesRegex(RuntimeError, 'only Razorpay test keys'):
                    dev.environment('demo', 8088, razorpay_test_config=config)
            config.write_text('RAZORPAY_KEY_ID=rzp_test_fixture\n')
            with self.assertRaisesRegex(RuntimeError, 'RAZORPAY_KEY_SECRET'):
                dev.environment('demo', 8088, razorpay_test_config=config)

    def test_default_demo_disables_inherited_test_payment_opt_in(self):
        with patch.dict(os.environ, {'FAMSCRIBE_DEMO_RAZORPAY_ENABLED': '1'}):
            env = dev.environment('demo', 8088)
            self.assertEqual(env['FAMSCRIBE_DEMO_RAZORPAY_ENABLED'], '')

    def test_auth0_and_razorpay_can_be_enabled_together(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {}, clear=True):
            config = Path(directory) / 'private.env'
            config.write_text(
                'AUTH0_DOMAIN=fixture.auth0.com\nAUTH0_CLIENT_ID=fixture-client\n'
                'AUTH0_CLIENT_SECRET=fixture-secret\nRAZORPAY_KEY_ID=rzp_test_fixture\n'
                'RAZORPAY_KEY_SECRET=fixture-payment-secret\n'
            )
            env = dev.environment('demo', 8088, auth0_config=config, razorpay_test_config=config)
            self.assertEqual(env['FAMSCRIBE_DEMO_AUTH0_ENABLED'], '1')
            self.assertEqual(env['FAMSCRIBE_DEMO_RAZORPAY_ENABLED'], '1')
            self.assertEqual(env['RAZORPAY_WEBHOOK_SECRET'], '')

    def test_database_readiness_does_not_hide_a_broken_signin_page(self):
        ready_response = MagicMock()
        ready_response.__enter__.return_value.status = 200
        ready_response.__enter__.return_value.headers = {'X-Famscribe-Dev-Instance': 'fixture'}
        ready_response.__enter__.return_value.read.return_value = b'{"status": "ready"}'
        opener = MagicMock()
        opener.open.side_effect = [
            ready_response,
            dev.urllib.error.HTTPError(
                'http://127.0.0.1:8088/creator/auth/sign-in/', 500, 'Broken import', {}, None
            ),
        ]
        with patch.object(dev.urllib.request, 'build_opener', return_value=opener):
            self.assertFalse(dev.health('http://127.0.0.1:8088', 'fixture'))
        self.assertEqual(opener.open.call_count, 2)

    def test_ready_server_requires_successful_signin_rendering(self):
        ready_response = MagicMock()
        ready_response.__enter__.return_value.status = 200
        ready_response.__enter__.return_value.headers = {'X-Famscribe-Dev-Instance': 'fixture'}
        ready_response.__enter__.return_value.read.return_value = b'{"status": "ready"}'
        signin_response = MagicMock()
        signin_response.__enter__.return_value.status = 200
        opener = MagicMock()
        opener.open.side_effect = [ready_response, signin_response]
        with patch.object(dev.urllib.request, 'build_opener', return_value=opener):
            self.assertTrue(dev.health('http://127.0.0.1:8088', 'fixture'))

    def test_auth0_opt_in_imports_only_auth0_keys_and_refuses_mixed_providers(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {}, clear=True):
            config = Path(directory) / 'auth0.env'
            config.write_text(
                'AUTH0_DOMAIN=fixture.auth0.com\nAUTH0_CLIENT_ID=fixture-client\nAUTH0_CLIENT_SECRET=fixture-secret\nDB_PASSWORD=must-not-import\nRAZORPAY_KEY_SECRET=must-not-import\n'
            )
            env = dev.environment('demo', 8088, auth0_config=config)
            self.assertEqual(env['AUTH0_DOMAIN'], 'fixture.auth0.com')
            self.assertEqual(env['FAMSCRIBE_DEMO_AUTH0_ENABLED'], '1')
            self.assertNotIn('DB_PASSWORD', env)
            self.assertNotIn('RAZORPAY_KEY_SECRET', env)
            self.assertEqual(dev.environment('demo', 8088)['FAMSCRIBE_DEMO_AUTH0_ENABLED'], '')
            with self.assertRaises(RuntimeError):
                dev.environment('project', 8088, auth0_config=config)
            with self.assertRaises(RuntimeError):
                dev.environment('demo', 8088, google_config=config, auth0_config=config)
            config.write_text('AUTH0_DOMAIN=fixture.auth0.com\nAUTH0_CLIENT_ID=fixture-client\n')
            with self.assertRaisesRegex(RuntimeError, 'AUTH0_CLIENT_SECRET'):
                dev.environment('demo', 8088, auth0_config=config)

    def test_google_opt_in_imports_only_oauth_keys_and_keeps_demo_isolated(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {}, clear=True):
            config = Path(directory) / 'google.env'
            config.write_text(
                'GOOGLE_CLIENT_ID=test-client\nGOOGLE_CLIENT_SECRET=test-secret\nRAZORPAY_KEY_SECRET=must-not-import\nDB_PASSWORD=must-not-import\n'
            )
            env = dev.environment('demo', 8088, Path(directory), config)
            self.assertEqual(env['GOOGLE_CLIENT_ID'], 'test-client')
            self.assertEqual(env['FAMSCRIBE_DEMO_GOOGLE_ENABLED'], '1')
            self.assertNotIn('RAZORPAY_KEY_SECRET', env)
            self.assertNotIn('DB_PASSWORD', env)
            self.assertEqual(env['FAMSCRIBE_DEMO_URL'], 'http://127.0.0.1:8088')
            self.assertEqual(dev.environment('demo', 8088)['FAMSCRIBE_DEMO_GOOGLE_ENABLED'], '')
            with self.assertRaises(RuntimeError):
                dev.environment('project', 8088, google_config=config)

    def test_missing_google_credentials_are_refused_before_start(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / 'google.env'
            config.write_text('GOOGLE_CLIENT_ID=test-client\n')
            with self.assertRaisesRegex(RuntimeError, 'GOOGLE_CLIENT_SECRET'):
                dev.environment('demo', 8088, google_config=config)

    def test_existing_unmarked_data_is_not_seeded(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'important').write_text('preserve')
            with self.assertRaises(RuntimeError):
                dev.prepare_demo(root)
            self.assertEqual((root / 'important').read_text(), 'preserve')
            self.assertFalse((root / '.famscribe-demo').exists())
        with self.assertRaises(RuntimeError):
            dev.prepare_demo(dev.ROOT)

    def test_empty_directory_can_be_prepared_repeatedly(self):
        with tempfile.TemporaryDirectory() as directory:
            root = dev.prepare_demo(directory)
            (root / 'edited').write_text('keep')
            self.assertEqual(dev.prepare_demo(root), root)
            self.assertEqual((root / 'edited').read_text(), 'keep')

    def test_stale_pid_cannot_stop_an_unrelated_process(self):
        with patch.object(
            Path, 'read_bytes', return_value=b'python\0other-script.py\0--instance\0matching\0'
        ):
            self.assertFalse(dev.owned_process({'pid': 123, 'instance': 'matching'}))
        with patch.object(
            Path, 'read_bytes', return_value=str(dev.SCRIPT).encode() + b'\0--instance\0different\0'
        ):
            self.assertFalse(dev.owned_process({'pid': 123, 'instance': 'matching'}))
        with patch.object(
            Path,
            'read_bytes',
            return_value=str(dev.SCRIPT).encode() + b'\0serve\0--instance\0matching\0',
        ):
            self.assertTrue(dev.owned_process({'pid': 123, 'instance': 'matching'}))

    def test_port_fallback_and_exact_port(self):
        probe = MagicMock()
        probe.__enter__.return_value = probe
        with patch.object(dev.socket, 'socket', return_value=probe):
            probe.bind.side_effect = [OSError(errno.EADDRINUSE, 'busy'), None]
            self.assertEqual(dev.choose_port(8080), 8081)
            probe.bind.side_effect = OSError(errno.EADDRINUSE, 'busy')
            with self.assertRaises(RuntimeError):
                dev.choose_port(8080, exact=True)
            probe.bind.side_effect = OSError(errno.EPERM, 'restricted')
            with self.assertRaisesRegex(RuntimeError, 'permit binding'):
                dev.choose_port(8080)

    def test_production_refusal_precedes_migration(self):
        with (
            patch.object(dev, 'interpreter', return_value='python'),
            patch.object(dev.subprocess, 'run') as run,
        ):
            run.side_effect = dev.subprocess.CalledProcessError(1, 'production-refused')
            with self.assertRaises(dev.subprocess.CalledProcessError):
                dev.preflight('project', 8080, None)
            self.assertEqual(run.call_count, 1)
            self.assertIn('settings.IS_PRODUCTION', run.call_args.args[0][-1])

    def test_start_is_idempotent_for_an_owned_ready_server(self):
        state = {'url': 'http://127.0.0.1:8080', 'mode': 'demo', 'instance': 'token'}
        with (
            patch.object(dev, 'state_lock'),
            patch.object(dev, 'read_state', return_value=state),
            patch.object(dev, 'owned_process', return_value=True),
            patch.object(dev, 'health', return_value=True),
            patch.object(dev, 'preflight') as preflight,
            patch.object(dev.subprocess, 'Popen') as launch,
        ):
            dev.start(argparse.Namespace())
            preflight.assert_not_called()
            launch.assert_not_called()

    def test_stop_does_not_signal_unowned_pid(self):
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(dev, 'STATE_DIR', Path(directory)),
            patch.object(dev, 'STATE_FILE', Path(directory) / 'state.json'),
            patch.object(dev, 'owned_process', return_value=False),
            patch.object(dev.os, 'killpg') as signal,
        ):
            dev.stop(None)
            signal.assert_not_called()


if __name__ == '__main__':
    unittest.main()
