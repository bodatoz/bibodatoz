# apps/admin_produksi/views_streaming.py
"""
HLS Streaming System - IMPROVED VERSION with Better Cleanup
"""

from django.http import JsonResponse
from django.views.decorators.http import require_GET, require_POST
from django.contrib.auth.decorators import login_required
from django.conf import settings
from .models import Machine
import subprocess
import threading
import time
import os
import shutil
import sys
import logging
import signal

logger = logging.getLogger(__name__)

# ==================== FFMPEG DETECTION ====================


def get_ffmpeg_path():
    """Auto-detect FFmpeg path"""
    # Try system PATH first
    try:
        result = subprocess.run(
            ['ffmpeg', '-version'],
            capture_output=True,
            timeout=5,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == 'win32' else 0
        )
        if result.returncode == 0:
            return 'ffmpeg'
    except:
        pass

    # Windows common paths
    if sys.platform == 'win32':
        paths = [
            r'C:\ProgramData\chocolatey\bin\ffmpeg.exe',
            r'C:\ffmpeg\bin\ffmpeg.exe',
            r'C:\Program Files\ffmpeg\bin\ffmpeg.exe',
        ]
        for path in paths:
            if os.path.exists(path):
                return path

    raise FileNotFoundError("FFmpeg not found")


_FFMPEG_PATH = None


def get_cached_ffmpeg_path():
    global _FFMPEG_PATH
    if _FFMPEG_PATH is None:
        _FFMPEG_PATH = get_ffmpeg_path()
    return _FFMPEG_PATH


# ==================== STREAM MANAGER ====================

active_hls_streams = {}
hls_lock = threading.Lock()
cleanup_thread = None
cleanup_running = False


class HLSStreamManager:
    """Enhanced Stream Manager with Better Cleanup"""

    def __init__(self, machine_id, rtsp_url, hls_dir):
        self.machine_id = machine_id
        self.rtsp_url = rtsp_url
        self.hls_dir = hls_dir
        self.process = None
        self.started_at = None
        self.playlist_url = None
        self.monitor_thread = None
        self.should_stop = False

    def start(self):
        """Start FFmpeg HLS transcoding"""
        try:
            # Ensure clean directory
            if os.path.exists(self.hls_dir):
                shutil.rmtree(self.hls_dir, ignore_errors=True)
            os.makedirs(self.hls_dir, exist_ok=True)

            ffmpeg_path = get_cached_ffmpeg_path()
            playlist_file = os.path.join(self.hls_dir, 'stream.m3u8')
            segment_pattern = os.path.join(self.hls_dir, 'segment%05d.ts')

            # FFmpeg command
            cmd = [
                ffmpeg_path,
                '-rtsp_transport', 'tcp',
                '-i', self.rtsp_url,
                '-c:v', 'libx264',
                '-preset', 'ultrafast',  # Fastest encoding
                '-tune', 'zerolatency',
                '-profile:v', 'baseline',
                '-b:v', '800k',
                '-maxrate', '1000k',
                '-bufsize', '1500k',
                '-g', '60',
                '-an',  # No audio
                '-f', 'hls',
                '-hls_time', '2',
                '-hls_list_size', '5',
                '-hls_flags', 'delete_segments+append_list',
                '-hls_segment_type', 'mpegts',
                '-hls_segment_filename', segment_pattern,
                '-reconnect', '1',
                '-reconnect_streamed', '1',
                '-reconnect_delay_max', '5',
                '-loglevel', 'error',  # IMPORTANT: Only show errors
                playlist_file
            ]

            logger.info(f"[HLS] Starting stream for machine {self.machine_id}")

            # Start FFmpeg
            creation_flags = subprocess.CREATE_NO_WINDOW if sys.platform == 'win32' else 0
            self.process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                stdin=subprocess.PIPE,
                creationflags=creation_flags
            )

            self.started_at = time.time()
            self.playlist_url = f'/media/hls/{self.machine_id}/stream.m3u8'

            # Wait for playlist
            max_wait = 10
            waited = 0
            while not os.path.exists(playlist_file) and waited < max_wait:
                if self.process.poll() is not None:
                    # Process died - get error
                    stderr = self.process.stderr.read(
                        500).decode('utf-8', errors='ignore')
                    raise Exception(f"FFmpeg died: {stderr}")
                time.sleep(0.5)
                waited += 0.5

            if not os.path.exists(playlist_file):
                raise Exception("Timeout waiting for playlist")

            # Start monitor thread
            self.monitor_thread = threading.Thread(
                target=self._monitor_process, daemon=True)
            self.monitor_thread.start()

            logger.info(
                f"[HLS] Stream started successfully for machine {self.machine_id}")
            return True

        except Exception as e:
            logger.error(f"[HLS] Start failed: {str(e)}")
            self.cleanup()
            raise

    def _monitor_process(self):
        """Monitor FFmpeg process health"""
        while not self.should_stop:
            if self.process and self.process.poll() is not None:
                logger.warning(
                    f"[HLS] Process died for machine {self.machine_id}")
                break
            time.sleep(5)

    def stop(self):
        """Stop FFmpeg gracefully"""
        self.should_stop = True

        if self.process and self.process.poll() is None:
            try:
                logger.info(
                    f"[HLS] Stopping stream for machine {self.machine_id}")

                # Try graceful shutdown first
                if sys.platform == 'win32':
                    # Windows: send Ctrl+C
                    self.process.send_signal(signal.CTRL_C_EVENT)
                else:
                    # Linux/Mac: send SIGTERM
                    self.process.terminate()

                # Wait up to 3 seconds
                try:
                    self.process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    # Force kill if not stopped
                    logger.warning(
                        f"[HLS] Force killing FFmpeg for machine {self.machine_id}")
                    self.process.kill()
                    self.process.wait()

                logger.info(
                    f"[HLS] Stream stopped for machine {self.machine_id}")
            except Exception as e:
                logger.error(f"[HLS] Error stopping: {str(e)}")
                try:
                    self.process.kill()
                except:
                    pass

    def cleanup(self):
        """Full cleanup"""
        self.stop()

        # Wait for monitor thread
        if self.monitor_thread and self.monitor_thread.is_alive():
            self.monitor_thread.join(timeout=2)

        # Remove files
        if os.path.exists(self.hls_dir):
            try:
                shutil.rmtree(self.hls_dir, ignore_errors=True)
                logger.info(
                    f"[HLS] Cleaned up files for machine {self.machine_id}")
            except Exception as e:
                logger.error(f"[HLS] Cleanup error: {str(e)}")

    def is_alive(self):
        """Check if running"""
        return self.process is not None and self.process.poll() is None

    def get_info(self):
        """Get stream info"""
        uptime = int(time.time() - self.started_at) if self.started_at else 0
        return {
            'machine_id': self.machine_id,
            'alive': self.is_alive(),
            'uptime_seconds': uptime,
            'playlist_url': self.playlist_url
        }


# ==================== CLEANUP DAEMON ====================

def cleanup_daemon():
    """Background cleanup for dead streams"""
    global cleanup_running
    logger.info("[HLS] Cleanup daemon started")

    while cleanup_running:
        try:
            time.sleep(30)

            with hls_lock:
                dead = []
                for machine_id, manager in active_hls_streams.items():
                    if not manager.is_alive():
                        logger.warning(
                            f"[HLS] Dead stream detected: {machine_id}")
                        dead.append(machine_id)

                for machine_id in dead:
                    active_hls_streams[machine_id].cleanup()
                    del active_hls_streams[machine_id]
                    logger.info(f"[HLS] Cleaned up dead stream: {machine_id}")

        except Exception as e:
            logger.error(f"[HLS] Cleanup daemon error: {str(e)}")

    logger.info("[HLS] Cleanup daemon stopped")


def start_cleanup_daemon():
    """Start cleanup daemon"""
    global cleanup_thread, cleanup_running

    if cleanup_thread is None or not cleanup_thread.is_alive():
        cleanup_running = True
        cleanup_thread = threading.Thread(target=cleanup_daemon, daemon=True)
        cleanup_thread.start()


# ==================== DJANGO VIEWS ====================

@login_required
@require_POST
def start_hls_stream(request, machine_id):
    """
    Start HLS stream - AUTO STOPS OLD STREAM FIRST!
    IMPROVED VERSION with Password Verification & Better Debugging
    """
    try:
        # ========== STEP 0: VERIFY FFMPEG AVAILABLE (NEW!) ==========
        try:
            ffmpeg_path = get_cached_ffmpeg_path()
            print(f"[HLS] ✅ FFmpeg found at: {ffmpeg_path}")
        except FileNotFoundError as e:
            print(f"[HLS] ❌ CRITICAL: FFmpeg not found!")
            return JsonResponse({
                'success': False,
                'error': (
                    '❌ FFmpeg tidak terinstall di server!\n\n'
                    '📋 FFmpeg diperlukan untuk streaming CCTV.\n\n'
                    '💡 Solusi untuk Admin Server:\n\n'
                    '**Ubuntu/Debian:**\n'
                    '```\n'
                    'sudo apt update\n'
                    'sudo apt install ffmpeg -y\n'
                    'ffmpeg -version  # verify\n'
                    'sudo systemctl restart gunicorn  # restart Django\n'
                    '```\n\n'
                    '**Windows Server:**\n'
                    '1. Download FFmpeg: https://www.gyan.dev/ffmpeg/builds/\n'
                    '2. Extract ke C:\\ffmpeg\n'
                    '3. Tambahkan C:\\ffmpeg\\bin ke System PATH\n'
                    '4. Restart server\n\n'
                    '**Setelah install, refresh halaman ini.**'
                ),
                'installation_required': True,
                'server_os': sys.platform
            }, status=503)
        except Exception as e:
            print(f"[HLS] ❌ Error checking FFmpeg: {str(e)}")
            return JsonResponse({
                'success': False,
                'error': f'Error checking FFmpeg: {str(e)}'
            }, status=500)

        # ========== STEP 1: GET MACHINE ==========
        machine = Machine.objects.get(id=machine_id)

        # ========== STEP 2: VALIDATE CCTV CONFIG EXISTS ==========
        if not machine.has_cctv():
            print(f"[HLS] ❌ Machine {machine_id} has no CCTV configured")
            return JsonResponse({
                'success': False,
                'error': 'Machine tidak memiliki konfigurasi CCTV. Silakan edit machine dan setup CCTV terlebih dahulu.'
            }, status=404)

        # ========== STEP 3: CRITICAL - CHECK PASSWORD BEFORE PROCEEDING ==========
        print(f"\n{'='*70}")
        print(f"[HLS] STARTING STREAM for Machine ID: {machine_id}")
        print(f"{'='*70}")
        print(f"Machine Name: {machine.machine_name}")
        print(f"DVR IP: {machine.dvr_ip}")
        print(f"DVR Port: {machine.dvr_port}")
        print(f"Username: {machine.cctv_username}")
        print(
            f"Password in DB: {'SET (length=' + str(len(machine.cctv_password)) + ')' if machine.cctv_password else 'NOT SET ❌'}")
        print(f"Brand: {machine.cctv_brand}")
        print(f"Channel: {machine.camera_channel}")
        print(f"Stream Quality: {machine.stream_quality}")

        # CRITICAL CHECK: Password must exist
        if not machine.cctv_password:
            print(f"[HLS] ❌ CRITICAL ERROR: Password is None/empty!")
            print(f"{'='*70}\n")
            return JsonResponse({
                'success': False,
                'error': (
                    '❌ Password CCTV tidak tersimpan di database!\n\n'
                    'Solusi:\n'
                    '1. Edit machine ini\n'
                    '2. Pastikan CCTV enabled\n'
                    '3. ISI password DVR\n'
                    '4. Test connection untuk verify\n'
                    '5. Klik Save All Changes\n'
                    '6. Coba streaming lagi'
                )
            }, status=500)

        # ========== STEP 4: GET RTSP URL ==========
        rtsp_url = machine.get_rtsp_url()
        if not rtsp_url:
            print(f"[HLS] ❌ RTSP URL generation failed!")
            print(f"{'='*70}\n")
            return JsonResponse({
                'success': False,
                'error': 'RTSP URL tidak dapat di-generate. Check konfigurasi CCTV.'
            }, status=404)

        # Mask password for logging
        masked_url = rtsp_url.replace(
            machine.cctv_password, '****') if machine.cctv_password else rtsp_url
        print(f"RTSP URL (masked): {masked_url}")
        print(f"{'='*70}\n")

        # ========== STEP 5: START CLEANUP DAEMON ==========
        start_cleanup_daemon()

        with hls_lock:
            # ========== STEP 6: STOP OLD STREAM IF EXISTS ==========
            if machine_id in active_hls_streams:
                print(f"[HLS] 🔄 Stopping old stream for machine {machine_id}")
                old_manager = active_hls_streams[machine_id]
                old_manager.cleanup()
                del active_hls_streams[machine_id]
                time.sleep(1)  # Give time for cleanup

            # ========== STEP 7: CREATE HLS DIRECTORY ==========
            hls_dir = os.path.join(settings.MEDIA_ROOT, 'hls', str(machine_id))

            # ========== STEP 8: CREATE STREAM MANAGER ==========
            manager = HLSStreamManager(machine_id, rtsp_url, hls_dir)

            try:
                print(f"[HLS] 🚀 Attempting to start FFmpeg stream...")
                manager.start()
                active_hls_streams[machine_id] = manager

                print(
                    f"[HLS] ✅ Stream started SUCCESSFULLY for machine {machine_id}\n")

                return JsonResponse({
                    'success': True,
                    'message': 'HLS stream started successfully',
                    'playlist_url': manager.playlist_url,
                    'info': manager.get_info()
                })

            except Exception as e:
                error_msg = str(e)
                # Truncate long FFmpeg output
                if len(error_msg) > 500:
                    error_msg = error_msg[:500] + "... (truncated)"

                print(f"[HLS] ❌ Start FAILED for machine {machine_id}")
                print(f"[HLS] Error: {error_msg}\n")

                # ========== ENHANCED ERROR MESSAGES ==========
                if '401' in error_msg or 'Unauthorized' in error_msg:
                    return JsonResponse({
                        'success': False,
                        'error': (
                            '❌ 401 Unauthorized - DVR menolak koneksi!\n\n'
                            '🔍 Kemungkinan Penyebab:\n'
                            '1. Password SALAH atau tidak match dengan DVR\n'
                            '2. Username salah\n'
                            '3. RTSP access disabled di DVR\n'
                            '4. DVR memblokir koneksi\n\n'
                            '💡 Solusi:\n'
                            '→ Edit machine ini\n'
                            '→ Test Connection dengan password yang BENAR\n'
                            '→ Pastikan test berhasil sebelum Save\n'
                            '→ Klik Save All Changes\n'
                            '→ Check DVR settings: RTSP harus enabled\n\n'
                            f'📋 Debug Info:\n'
                            f'- DVR IP: {machine.dvr_ip}\n'
                            f'- Username: {machine.cctv_username}\n'
                            f'- Password Length: {len(machine.cctv_password)} chars'
                        ),
                        'debug': {
                            'machine_id': machine_id,
                            'dvr_ip': machine.dvr_ip,
                            'username': machine.cctv_username,
                            'password_length': len(machine.cctv_password) if machine.cctv_password else 0,
                            'brand': machine.cctv_brand,
                            'channel': machine.camera_channel,
                        }
                    }, status=500)

                elif 'Connection refused' in error_msg or 'Network is unreachable' in error_msg:
                    return JsonResponse({
                        'success': False,
                        'error': (
                            '❌ Network Error - Tidak dapat connect ke DVR!\n\n'
                            '🔍 Kemungkinan Penyebab:\n'
                            '1. DVR offline atau mati\n'
                            '2. IP address salah\n'
                            '3. Network tidak terhubung\n'
                            '4. Firewall memblokir koneksi\n\n'
                            '💡 Solusi:\n'
                            f'→ Ping {machine.dvr_ip} dari server\n'
                            '→ Check DVR status (nyala/mati)\n'
                            '→ Verify IP address benar\n'
                            '→ Check firewall settings'
                        )
                    }, status=500)

                elif 'timed out' in error_msg or 'Timeout' in error_msg:
                    return JsonResponse({
                        'success': False,
                        'error': (
                            '❌ Connection Timeout!\n\n'
                            '🔍 DVR tidak merespon dalam waktu yang ditentukan.\n\n'
                            '💡 Solusi:\n'
                            '→ Check network connection\n'
                            '→ Verify DVR is online\n'
                            f'→ Try ping {machine.dvr_ip}\n'
                            '→ Check if RTSP port open'
                        )
                    }, status=500)

                else:
                    # Generic error
                    return JsonResponse({
                        'success': False,
                        'error': f'❌ Failed to start stream: {error_msg}'
                    }, status=500)

    except Machine.DoesNotExist:
        print(f"[HLS] ❌ Machine {machine_id} not found in database\n")
        return JsonResponse({
            'success': False,
            'error': 'Machine not found'
        }, status=404)

    except Exception as e:
        print(f"[HLS] ❌ Unexpected error for machine {machine_id}: {str(e)}")
        import traceback
        traceback.print_exc()
        print()

        return JsonResponse({
            'success': False,
            'error': f'Server error: {str(e)}'
        }, status=500)


@login_required
@require_POST
def stop_hls_stream(request, machine_id):
    """Stop HLS stream"""
    with hls_lock:
        if machine_id in active_hls_streams:
            manager = active_hls_streams[machine_id]
            manager.cleanup()
            del active_hls_streams[machine_id]

            return JsonResponse({
                'success': True,
                'message': 'Stream stopped'
            })
        else:
            return JsonResponse({
                'success': False,
                'message': 'No active stream'
            }, status=404)


@login_required
@require_GET
def check_stream_status(request, machine_id):
    """Check stream status"""
    with hls_lock:
        if machine_id in active_hls_streams:
            manager = active_hls_streams[machine_id]

            if manager.is_alive():
                return JsonResponse({
                    'active': True,
                    'info': manager.get_info()
                })
            else:
                manager.cleanup()
                del active_hls_streams[machine_id]
                return JsonResponse({
                    'active': False,
                    'message': 'Stream died'
                })
        else:
            return JsonResponse({
                'active': False,
                'message': 'No stream running'
            })


@login_required
@require_GET
def list_active_streams(request):
    """List all active streams"""
    with hls_lock:
        streams = [manager.get_info()
                   for manager in active_hls_streams.values()]
        return JsonResponse({
            'success': True,
            'count': len(streams),
            'streams': streams
        })


@login_required
@require_POST
def stop_all_streams(request):
    """Stop ALL streams"""
    with hls_lock:
        count = len(active_hls_streams)

        for machine_id, manager in list(active_hls_streams.items()):
            try:
                manager.cleanup()
            except Exception as e:
                logger.error(
                    f"[HLS] Error stopping stream {machine_id}: {str(e)}")

        active_hls_streams.clear()

        logger.info(f"[HLS] Stopped all {count} streams")

        return JsonResponse({
            'success': True,
            'message': f'Stopped {count} stream(s)'
        })


@login_required
@require_GET
def stream_health_check(request):
    """Health check"""
    ffmpeg_available = False
    ffmpeg_version = None

    try:
        ffmpeg_path = get_cached_ffmpeg_path()
        result = subprocess.run(
            [ffmpeg_path, '-version'],
            capture_output=True,
            timeout=5,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == 'win32' else 0
        )
        if result.returncode == 0:
            ffmpeg_available = True
            version_line = result.stdout.decode('utf-8').split('\n')[0]
            ffmpeg_version = version_line.replace(
                'ffmpeg version ', '').split(' ')[0]
    except Exception as e:
        logger.error(f"[HLS] Health check failed: {str(e)}")

    hls_root = os.path.join(settings.MEDIA_ROOT, 'hls')
    hls_exists = os.path.exists(hls_root)
    hls_writable = os.access(hls_root, os.W_OK) if hls_exists else False

    with hls_lock:
        active_count = len(active_hls_streams)

    return JsonResponse({
        'success': True,
        'ffmpeg': {
            'available': ffmpeg_available,
            'version': ffmpeg_version
        },
        'hls_directory': {
            'path': hls_root,
            'exists': hls_exists,
            'writable': hls_writable
        },
        'active_streams': active_count,
        'cleanup_daemon_running': cleanup_running
    })
