"""音频层：快门音效 + （预留的）BGM 列表循环与展示期压低音量。

线程模型：全部在主线程调用。pygame.mixer 内部线程安全，music 与 Sound 走不同
通道，音效不会掐断 BGM —— 这正是不能用 winsound 的原因。
"""

from __future__ import annotations

import logging
import os

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import pygame  # noqa: E402  (必须在设置环境变量之后导入)

import config

log = logging.getLogger(__name__)


class Audio:
    def __init__(self) -> None:
        self._ready = False
        self._shutter: pygame.mixer.Sound | None = None
        self._volume = float(config.DEFAULT_VOLUME)
        self._ducked = False
        self._bgm: list[str] = []
        self._bgm_index = 0

    # -- 生命周期 ---------------------------------------------------------- #
    def start(self) -> bool:
        """初始化混音器并加载音效。失败不抛异常，界面照常可用（只是没声音）。"""
        try:
            pygame.mixer.init(
                frequency=config.AUDIO_FREQUENCY,
                size=config.AUDIO_SIZE,
                channels=config.AUDIO_CHANNELS,
                buffer=config.AUDIO_BUFFER,
            )
            pygame.mixer.set_num_channels(config.AUDIO_CHANNELS_COUNT)
            self._ready = True
        except Exception:  # noqa: BLE001 - 无声卡/被占用时降级
            log.exception("pygame.mixer.init failed; running without audio")
            self._ready = False
            return False

        if config.SHUTTER_SOUND.exists():
            try:
                self._shutter = pygame.mixer.Sound(str(config.SHUTTER_SOUND))
            except Exception:  # noqa: BLE001
                log.exception("failed to load shutter sound")
        else:
            log.warning("shutter sound missing: %s", config.SHUTTER_SOUND)

        self._bgm = self._discover_bgm()
        self.set_volume(self._volume)
        return True

    def stop(self) -> None:
        if not self._ready:
            return
        try:
            pygame.mixer.music.stop()
        except Exception:  # noqa: BLE001
            pass
        try:
            pygame.mixer.quit()
        except Exception:  # noqa: BLE001
            pass
        self._ready = False

    # -- 音量 -------------------------------------------------------------- #
    @property
    def volume(self) -> float:
        return self._volume

    @property
    def ready(self) -> bool:
        return self._ready

    def set_volume(self, value: float) -> None:
        """0.0 - 1.0。同时作用于 BGM 与音效，滑块与这里双向同步。"""
        self._volume = min(max(float(value), 0.0), 1.0)
        if not self._ready:
            return
        try:
            pygame.mixer.music.set_volume(self._music_level())
        except Exception:  # noqa: BLE001
            pass
        if self._shutter is not None:
            self._shutter.set_volume(self._volume)

    def _music_level(self) -> float:
        return self._volume * (config.DUCK_VOLUME if self._ducked else 1.0)

    # -- 音效 -------------------------------------------------------------- #
    def play_shutter(self) -> None:
        if not self._ready or self._shutter is None:
            return
        try:
            self._shutter.set_volume(self._volume)
            channel = self._shutter.play()
            if channel is None:  # 通道用尽时给 BGM 的通道也要让出来
                pygame.mixer.set_num_channels(config.AUDIO_CHANNELS_COUNT + 2)
                self._shutter.play()
        except Exception:  # noqa: BLE001
            log.exception("shutter playback failed")

    # -- 展示期压低音量 ---------------------------------------------------- #
    def duck(self) -> None:
        """进入展示态：BGM 音量压低，音效不受影响。"""
        if self._ducked:
            return
        self._ducked = True
        if self._ready:
            try:
                pygame.mixer.music.set_volume(self._music_level())
            except Exception:  # noqa: BLE001
                pass

    def unduck(self) -> None:
        if not self._ducked:
            return
        self._ducked = False
        if self._ready:
            try:
                pygame.mixer.music.set_volume(self._music_level())
            except Exception:  # noqa: BLE001
                pass

    # -- BGM（当前没有素材，接口先留着） ---------------------------------- #
    def _discover_bgm(self) -> list[str]:
        if not config.BGM_DIR.exists():
            return []
        files = [
            str(p) for p in sorted(config.BGM_DIR.iterdir())
            if p.suffix.lower() in config.BGM_EXTS and p.is_file()
        ]
        if files:
            log.info("found %d BGM track(s)", len(files))
        return files

    def start_bgm(self) -> None:
        if not self._ready or not self._bgm:
            return
        self._bgm_index = 0
        self._play_track(0)

    def _play_track(self, index: int) -> None:
        if not self._bgm:
            return
        self._bgm_index = index % len(self._bgm)
        try:
            pygame.mixer.music.load(self._bgm[self._bgm_index])
            pygame.mixer.music.set_volume(self._music_level())
            pygame.mixer.music.play()
        except Exception:  # noqa: BLE001
            log.exception("failed to play %s", self._bgm[self._bgm_index])

    def poll(self) -> None:
        """在主循环里定期调用：一首放完自动切下一首。

        用 get_busy() 判断而不用 USEREVENT：后者依赖 pygame 自己的事件泵，
        而 Tk 主循环不会替它泵事件。
        """
        if not self._ready or not self._bgm:
            return
        try:
            if pygame.mixer.music.get_busy():
                return
            # 暂停状态不算“放完”，否则暂停期间会被强制切歌
            if self._ducked:
                return
            self._play_track(self._bgm_index + 1)
        except Exception:  # noqa: BLE001
            log.exception("bgm poll failed")
