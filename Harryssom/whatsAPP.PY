"""Small Selenium client for a user-operated WhatsApp Web session."""

import logging
from os import PathLike
from pathlib import Path
import re
import time
import random
from typing import Protocol, cast

from selenium import webdriver
from selenium.common.exceptions import (
    StaleElementReferenceException,
    TimeoutException,
    WebDriverException,
)
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.remote.webelement import WebElement
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

logger = logging.getLogger(__name__)

_CHAT_LIST = "#pane-side"
_MESSAGE_INPUT = "footer [contenteditable='true']"
_OUTGOING_MESSAGES = "#main div.message-out"
_INCOMING_MESSAGES = "#main div.message-in"
_UNREAD_WORDS = ("unread", "não lida", "não lido", "nao lida", "nao lido")
_PHONE_IN_CHAT_ID = re.compile(r"(\d{7,15})@c\.us")


class _ScriptExecutor(Protocol):
    def execute_script(self, script: str, *args: object) -> object: ...


def delay(a:int,b:int):
    time.sleep(random.randint(a,b))


def wait(driver: webdriver.Chrome, timeout: float = 30) -> bool:
    """Wait until the current page has finished loading."""
    WebDriverWait(driver, timeout).until(
        lambda browser: cast(_ScriptExecutor, browser).execute_script(
            "return document.readyState"
        )
        == "complete"
    )
    return True


def connection(timeout: float = 120) -> webdriver.Chrome | None:
    """Open WhatsApp Web and return the driver after the user logs in."""
    if timeout <= 0:
        raise ValueError("timeout must be greater than zero")

    driver: webdriver.Chrome | None = None
    try:
        driver = webdriver.Chrome()
        driver.maximize_window()
        driver.get("https://web.whatsapp.com/")
        wait(driver, timeout)
        WebDriverWait(driver, timeout).until(status)
    except TimeoutException:
        logger.warning("WhatsApp Web login timed out; scan the QR code and retry")
        if driver is not None:
            _quit_driver(driver)
        return None
    except WebDriverException:
        logger.exception("Could not start or connect to WhatsApp Web")
        if driver is not None:
            _quit_driver(driver)
        return None

    return driver

def status(driver: webdriver.Chrome | None) -> bool:
    """Return whether this driver has an active WhatsApp Web session."""
    if driver is None:
        return False

    try:
        return any(
            chat_list.is_displayed()
            for chat_list in driver.find_elements(By.CSS_SELECTOR, _CHAT_LIST)
        )
    except WebDriverException:
        logger.warning("Could not check the WhatsApp Web connection", exc_info=True)
        return False

def _verify_number(phone_number: str | int) -> bool:
    """Return whether a phone number contains 7 to 15 digits."""
    if isinstance(phone_number, bool):
        return False

    value = str(phone_number).strip()
    if not re.fullmatch(r"\+?[0-9\s().-]+", value):
        return False

    digits = re.sub(r"[^0-9]", "", value)
    return 7 <= len(digits) <= 15


def pick(driver: webdriver.Chrome, phone_number: str | int) -> bool:
    """Open the WhatsApp conversation for a phone number."""
    if not _verify_number(phone_number):
        logger.warning("Cannot open a conversation: invalid phone number")
        return False

    phone = re.sub(r"[^0-9]", "", str(phone_number))
    try:
        driver.get(f"https://web.whatsapp.com/send?phone={phone}")
        return wait(driver)
    except TimeoutException:
        logger.warning("WhatsApp conversation did not finish loading")
        return False
    except WebDriverException:
        logger.exception("Could not open the WhatsApp conversation")
        return False


def send(
    phone_number: str | int,
    mensage: str | PathLike[str],
    driver: webdriver.Chrome | None,
) -> bool:
    """Send text or a local file; image/video files are sent as media."""
    if not _verify_number(phone_number):
        logger.warning("Cannot send a message: invalid phone number")
        return False
    if driver is None or not status(driver):
        logger.warning("Cannot send without an active WhatsApp Web session")
        return False

    phone = re.sub(r"[^0-9]", "", str(phone_number))
    file_path: Path | None = None
    message: str | None = None
    if isinstance(mensage, PathLike):
        try:
            file_path = Path(mensage).expanduser().resolve(strict=True)
        except (OSError, RuntimeError, ValueError):
            logger.warning("The provided file path does not exist")
            return False
        if not file_path.is_file():
            logger.warning("The provided path is not a file")
            return False
    else:
        try:
            candidate = Path(mensage).expanduser()
            is_file = candidate.is_file()
        except (OSError, ValueError, RuntimeError):
            logger.warning("Could not inspect whether the message is a file path")
            return False
        if is_file:
            try:
                file_path = candidate.resolve(strict=True)
            except (OSError, ValueError, RuntimeError):
                logger.warning("Could not resolve the provided file path")
                return False
        elif not mensage.strip():
            logger.warning("Cannot send an empty message")
            return False
        else:
            message = mensage

    if not pick(driver, phone):
        return False
    if file_path is not None:
        return _send_file(driver, phone, file_path, conversation_open=True)
    if message is None:
        logger.error("No message or file was prepared for sending")
        return False
    return _send_text(driver, phone, message, conversation_open=True)

def _send_text(
    driver: webdriver.Chrome,
    phone: str,
    message: str,
    *,
    conversation_open: bool = False,
) -> bool:
    try:
        if not conversation_open and not pick(driver, phone):
            return False
        message_box = WebDriverWait(driver, 30).until(
            EC.element_to_be_clickable((By.CSS_SELECTOR, _MESSAGE_INPUT))
        )
        delay(3,10)
        message_box.click()
        for index, line in enumerate(message.splitlines() or [message]):
            if index:
                message_box.send_keys(Keys.SHIFT, Keys.ENTER)
            if line:
                message_box.send_keys(line)

        previous_count = len(
            driver.find_elements(By.CSS_SELECTOR, _OUTGOING_MESSAGES)
        )
        delay(3,10)
        message_box.send_keys(Keys.ENTER)
        WebDriverWait(driver, 15).until(
            lambda browser: len(
                browser.find_elements(By.CSS_SELECTOR, _OUTGOING_MESSAGES)
            )
            > previous_count
        )
    except TimeoutException:
        logger.warning("Message was not confirmed by WhatsApp Web")
        return False
    except WebDriverException:
        logger.exception("Could not send a message through WhatsApp Web")
        return False

    return True


def _send_file(
    driver: webdriver.Chrome,
    phone: str,
    file_path: Path,
    *,
    conversation_open: bool = False,
) -> bool:
    media_extensions = {
        ".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".heic", ".heif",
        ".tif", ".tiff", ".mp4", ".mov", ".avi", ".mkv", ".webm", ".3gp",
        ".3gpp", ".m4v",
    }
    is_media = file_path.suffix.casefold() in media_extensions
    try:
        if not conversation_open and not pick(driver, phone):
            return False
        WebDriverWait(driver, 30).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, _MESSAGE_INPUT))
        )
        attach_button = WebDriverWait(driver, 15).until(
            EC.element_to_be_clickable(
                (
                    By.CSS_SELECTOR,
                    "button[data-testid='attach-menu-plus'], "
                    "[data-testid='attach-menu-plus'], "
                    "button[aria-label='Attach'], button[aria-label='Anexar']",
                )
            )
        )
        attach_button.click()
        if is_media:
            option_selector = (
                "[data-testid='attach-image'], "
                "[aria-label='Photos & Videos'], "
                "[aria-label='Fotos e vídeos']"
            )
        else:
            option_selector = (
                "[data-testid='attach-document'], "
                "[aria-label='Document'], [aria-label='Documento']"
            )
        option = WebDriverWait(driver, 15).until(
            EC.element_to_be_clickable(
                (By.CSS_SELECTOR, option_selector)
            )
        )
        option.click()

        inputs = WebDriverWait(driver, 15).until(
            lambda browser: browser.find_elements(
                By.CSS_SELECTOR, "input[type='file']"
            )
        )
        if is_media:
            candidates = [
                element
                for element in inputs
                if any(
                    kind in (element.get_attribute("accept") or "").casefold()
                    for kind in ("image/", "video/")
                )
            ]
        else:
            candidates = [
                element
                for element in inputs
                if not any(
                    kind in (element.get_attribute("accept") or "").casefold()
                    for kind in ("image/", "video/")
                )
            ]
        if not candidates:
            logger.error("WhatsApp Web did not expose a compatible file input")
            return False
        candidates[-1].send_keys(str(file_path))

        message_box = WebDriverWait(driver, 15).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, _MESSAGE_INPUT))
        )
        previous_count = len(
            driver.find_elements(By.CSS_SELECTOR, _OUTGOING_MESSAGES)
        )
        message_box.send_keys(Keys.ENTER)
        WebDriverWait(driver, 30).until(
            lambda browser: len(
                browser.find_elements(By.CSS_SELECTOR, _OUTGOING_MESSAGES)
            )
            > previous_count
        )
    except TimeoutException:
        logger.warning("File was not confirmed by WhatsApp Web")
        return False
    except WebDriverException:
        logger.exception("Could not send a file through WhatsApp Web")
        return False

    return True

def send_photo(driver: webdriver.Chrome,
    phone: str,
    file_path: Path):
        return _send_file(driver,phone,file_path)

def send_video(driver: webdriver.Chrome,
    phone: str,
    file_path: Path):
        return _send_file(driver,phone,file_path)

def _receive(driver: webdriver.Chrome) -> tuple[str, str, str] | None:
    """Read the latest incoming message as (message, phone number, contact name)."""
    unread_chats = _unread_chats(driver)
    if unread_chats:
        phones: list[str] = []
        for chat in unread_chats:
            try:
                phone = _phone_from_chat(chat)
            except StaleElementReferenceException:
                continue
            if phone and phone not in phones:
                phones.append(phone)

        for phone in phones:
            if not pick(driver, phone):
                continue
            try:
                WebDriverWait(driver, 15).until(
                    EC.presence_of_element_located(
                        (By.CSS_SELECTOR, _INCOMING_MESSAGES)
                    )
                )
                received = _message_from_chat(driver, phone)
                if received is not None:
                    return received
            except StaleElementReferenceException:
                continue
            except TimeoutException:
                logger.debug(
                    "Unread chat did not expose an incoming message in time"
                )
        return None

    active_chats = driver.find_elements(By.CSS_SELECTOR, "#main")
    if not active_chats:
        return None
    phone = _phone_for_active_chat(driver, active_chats[0])
    if not phone or not pick(driver, phone):
        return None
    try:
        WebDriverWait(driver, 15).until(
            EC.presence_of_element_located(
                (By.CSS_SELECTOR, _INCOMING_MESSAGES)
            )
        )
    except TimeoutException:
        logger.debug("Active chat did not expose an incoming message in time")
        return None
    return _message_from_chat(driver, phone)

def _message_from_chat(
    driver: webdriver.Chrome,
    phone: str,
) -> tuple[str, str, str] | None:
    messages = driver.find_elements(By.CSS_SELECTOR, _INCOMING_MESSAGES)
    print("chat")
    time.sleep(5)
    if not messages:
        return None

    latest_message = messages[-1]
    text_parts = [
        text
        for element in latest_message.find_elements(
            By.CSS_SELECTOR, "span.selectable-text"
        )
        if (text := (element.get_attribute("innerText") or "").strip())
    ]
    message = (
        "\n".join(text_parts)
        if text_parts
        else latest_message.text.strip()
    )
    if not message:
        return None

    if not phone:
        raise RuntimeError(
            "WhatsApp Web did not expose a phone number for this chat"
        )
    return message, phone, _contact_name(driver)

def listen(driver: webdriver.Chrome) -> tuple[str, str, str]:
    """Wait for a new message and return (message, phone number, contact name)."""
    previous_count = len(
        driver.find_elements(By.CSS_SELECTOR, _INCOMING_MESSAGES)
    )
    while True:
        unread_chats = _unread_chats(driver)
        current_count = len(
            driver.find_elements(By.CSS_SELECTOR, _INCOMING_MESSAGES)
        )
        if unread_chats or current_count > previous_count:
            received = _receive(driver)
            if received is not None:
                return received
        previous_count = current_count
        print("listen")
        time.sleep(1)

def _unread_chats(driver: webdriver.Chrome) -> list[WebElement]:
    chats = driver.find_elements(
        By.CSS_SELECTOR,
        "#pane-side [data-testid='cell-frame-container'], "
        "#pane-side [role='listitem']",
    )
    unread_chats: list[WebElement] = []
    for chat in chats:
        labels = [
            chat.get_attribute("aria-label") or "",
            *(
                element.get_attribute("aria-label") or ""
                for element in chat.find_elements(By.CSS_SELECTOR, "[aria-label]")
            ),
        ]
        if any(
            word in label.casefold()
            for label in labels
            for word in _UNREAD_WORDS
        ):
            unread_chats.append(chat)
    return unread_chats

def _phone_from_chat(chat: WebElement) -> str:
    elements = [chat, *chat.find_elements(By.CSS_SELECTOR, "[data-id]")]
    for element in elements:
        match = _PHONE_IN_CHAT_ID.search(element.get_attribute("data-id") or "")
        if match:
            return match.group(1)
    return ""

def _phone_for_active_chat(
    driver: webdriver.Chrome,
    active_chat: WebElement,
) -> str:
    phone = _phone_from_chat(active_chat)
    if phone:
        return phone

    contact_name = _contact_name(driver).casefold()
    if not contact_name:
        return ""
    chats = driver.find_elements(
        By.CSS_SELECTOR,
        "#pane-side [data-testid='cell-frame-container'], "
        "#pane-side [role='listitem']",
    )
    for chat in chats:
        names = chat.find_elements(By.CSS_SELECTOR, "[title]")
        if any(
            (element.get_attribute("title") or "").casefold() == contact_name
            for element in names
        ):
            phone = _phone_from_chat(chat)
            if phone:
                return phone
    return ""

def _contact_name(driver: webdriver.Chrome) -> str:
    names = driver.find_elements(By.CSS_SELECTOR, "#main header span[title]")
    return (names[0].get_attribute("title") or "") if names else ""

def _quit_driver(driver: webdriver.Chrome) -> None:
    try:
        driver.quit()
    except WebDriverException:
        logger.debug("Could not close the Chrome session cleanly", exc_info=True)

if __name__=='__main__':
    driver = connection()
    #send(driver=driver, phone_number=5599984803624, mensage="funciona")
    pick(driver=driver, phone_number=5599984803624)
    sleep(10)
