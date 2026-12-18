"""Small Selenium client for a user-operated WhatsApp Web session."""

import logging
from os import PathLike
from pathlib import Path
import re
import time
import random


from selenium import webdriver
from selenium.common.exceptions import (
   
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



def delay(a:int,b:int):
    time.sleep(random.randint(a,b))

def wait(driver: webdriver.Chrome,Id_XPATH: str ) -> bool:
    """Wait until the current page has finished loading."""
    timeout: float = 30
    WebDriverWait(driver, timeout).until(
        EC.visibility_of_element_located((By.XPATH, Id_XPATH))
    )
    return True

def connection(timeout: float = 120) -> webdriver.Chrome | None:
    """Open WhatsApp Web and return the driver afte    EC.visibility_of_element_located((By.XPATH, Id_XPATH))ser logs in."""
    if timeout <= 0:
        raise ValueError("timeout must be greater than zero")

    driver: webdriver.Chrome | None = None
    try:
        driver = webdriver.Chrome()
        driver.maximize_window()
        driver.get("https://web.whatsapp.com/")
        wait(driver, '//*[@id="app"]/div/div/div[2]/div[2]/div[2]/div/div[2]/div[1]/div[2]/div/div/canvas')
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


def pick(driver: webdriver.Chrome, phone_number: str | int, Id_XPATH: str) -> bool:
    """Open the WhatsApp conversation for a phone number."""
    if not _verify_number(phone_number):
        logger.warning("Cannot open a conversation: invalid phone number")
        return False

    phone = re.sub(r"[^0-9]", "", str(phone_number))
    try:
        driver.get(f"https://web.whatsapp.com/send?phone={phone}")
        return wait(driver, Id_XPATH)
    except TimeoutException:
        logger.warning("WhatsApp conversation did not finish loading")
        return False
    except WebDriverException:
        logger.exception("Could not open the WhatsApp conversation")
        return False

def enter(driver: webdriver.Chrome) -> bool:
    """Press Enter and confirm the outgoing message appears in the chat."""
    try:
        message_box = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.CSS_SELECTOR, _MESSAGE_INPUT))
        )
        previous_count = len(
            driver.find_elements(By.CSS_SELECTOR, _OUTGOING_MESSAGES)
        )
        message_box.send_keys(Keys.ENTER)
        WebDriverWait(driver, 10).until(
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

def type(driver: webdriver.Chrome, message: str) -> None:
    """Type a message into the WhatsApp message box."""
    message_box = WebDriverWait(driver, 30).until(
        EC.element_to_be_clickable((By.CSS_SELECTOR, _MESSAGE_INPUT))
    )
    message_box.click()
    for index, line in enumerate(message.splitlines() or [message]):
        if index:
            message_box.send_keys(Keys.SHIFT)
        if line:
            message_box.send_keys(line)

def send(
    phone_number: str | int,
    mensage: str | PathLike[str],
    driver: webdriver.Chrome | None,
) -> bool:
    phone_number = re.sub(r"[^0-9]", "", str(phone_number))
    phone_number = re.sub(r"[^0-9]", "", str(phone_number))
    if driver is None or not pick(driver, phone_number,'//*[@id="main"]/footer/div[1]/div/span/div/div/div/div[3]/div[1]/p'):
        return False
    type(driver, str(mensage))
    delay(2,5)
    return enter(driver)

def _send(
    phone_number: str | int,
    file_path: str | PathLike[str],
    driver: webdriver.Chrome | None,
) -> bool:
    if driver is None:
        return False

    try:
        path = Path(file_path).expanduser().resolve(strict=True)
    except (OSError, RuntimeError, ValueError):
        logger.warning("Could not resolve the file path")
        return False
    if not path.is_file():
        logger.warning("The provided path is not a file")
        return False

    photo_extensions = {
        ".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".heic", ".heif",
        ".tif", ".tiff",
    }
    video_extensions = {
        ".mp4", ".mov", ".avi", ".mkv", ".webm", ".3gp", ".3gpp", ".m4v",
    }
    audio_extensions = {
        ".mp3", ".m4a", ".wav", ".ogg", ".opus", ".aac", ".flac", ".wma",
        ".amr",
    }
    document_extensions = {".docx", ".pdf"}
    extension = path.suffix.casefold()
    media_extensions = photo_extensions | video_extensions
    if extension not in media_extensions | audio_extensions | document_extensions:
        logger.warning("Unsupported file type: %s", extension or "(no extension)")
        return False

    if not pick(driver, phone_number,):
        return False

    is_media = extension in media_extensions
    try:
        WebDriverWait(driver, 30).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, _MESSAGE_INPUT))
        )
        attach_button = WebDriverWait(driver, 15).until(
            EC.element_to_be_clickable(
                (
                    str(By.CSS_SELECTOR),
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
        WebDriverWait(driver, 15).until(
            EC.element_to_be_clickable((By.CSS_SELECTOR, option_selector))
        ).click()

        inputs = WebDriverWait(driver, 15).until(
            lambda browser: browser.find_elements(
                By.CSS_SELECTOR, "input[type='file']"
            )
        )
        candidates = [
            element
            for element in inputs
            if any(
                media_type in (element.get_attribute("accept") or "").casefold()
                for media_type in ("image/", "video/")
            )
            == is_media
        ]
        if not candidates:
            logger.error("WhatsApp Web did not expose a compatible file input")
            return False
        candidates[-1].send_keys(str(path))
        return enter(driver)
    except TimeoutException:
        logger.warning("File was not confirmed by WhatsApp Web")
        return False
    except WebDriverException:
        logger.exception("Could not send a file through WhatsApp Web")
        return False


def send_photo(driver: webdriver.Chrome,
    phone: str,
    file_path: Path):
        return _send(phone, file_path, driver)

def send_video(driver: webdriver.Chrome,
    phone: str,
    file_path: Path):
        return _send(phone, file_path, driver)

def receive(driver: webdriver.Chrome, phone_number: str) -> tuple[str, str, str] | None:
    """Read the latest incoming message as (message, phone number, contact name)."""
    pick(driver, phone_number,'//*[@id="main"]/footer/div[1]/div/span/div/div/div/div[3]/div[1]/p')
    text=_message_from_chat(driver, phone_number)
    print(text)
    return text

def _message_from_chat(
    driver: webdriver.Chrome,
    phone: str,
) -> tuple[str, str, str] | None:
    print("chat")
    try:
        messages = WebDriverWait(driver, 10).until(
            lambda browser: browser.find_elements(
                By.CSS_SELECTOR, _INCOMING_MESSAGES
            )
        )
    except TimeoutException:
        logger.warning("No incoming message appeared in the selected chat")
        return None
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
    """Wait until a chat is unread, then return its latest incoming message."""
    while True:
        for chat in _unread_chats(driver):
            phone_number = _phone_from_chat(chat)
            if not phone_number:
                chat.click()
                phone_number = _phone_for_active_chat(driver, chat)
            if not phone_number:
                raise RuntimeError(
                    "WhatsApp Web marked a chat as unread, but its phone number "
                    "could not be extracted"
                )

            message = receive(driver, phone_number)
            if message is not None:
                return message
            logger.warning(
                "An unread chat was detected, but its message could not be read"
            )
        print("No unread chats found, waiting for 1 second before checking again...")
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
            chat.get_attribute("title") or "",
            *(
                element.get_attribute("aria-label") or ""
                for element in chat.find_elements(By.CSS_SELECTOR, "[aria-label]")
            ),
        ]
        has_unread_label = any(
            word in label.casefold()
            for label in labels
            for word in _UNREAD_WORDS
        )
        has_unread_badge = bool(
            chat.find_elements(
                By.CSS_SELECTOR,
                "[data-testid*='unread' i], [data-icon*='unread' i]",
            )
        )
        if has_unread_label or has_unread_badge:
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
    if driver is None:
        raise RuntimeError("Could not connect to WhatsApp Web")

    listen(driver)
    
   
 

