from time import sleep as delay
import threading
from pynput.mouse import Controller, Button
from pynput.keyboard import Listener, Key, KeyCode


class AutoClicker:
    def __init__(self, toggle_key: KeyCode, delay_time: float) -> None:
        print("Program starting")

        self.toggle_key: KeyCode = toggle_key
        self.delay_time: float = delay_time

        self._clicking: bool = False
        self._running: bool = True

        self.mouse: Controller = Controller()

        self.click_thread: threading.Thread = threading.Thread(target=self.clicker, daemon=True)
        self.click_thread.start()

    ##### The program properties
    @property
    def clicking(self) -> bool:
        return self._clicking

    @clicking.setter
    def clicking(self, value: bool) -> None:
        if value is True:
            self._clicking = True
        else:
            self._clicking = False

        print(f"Clicking at: {self.clicker.__name__} -> {self._clicking}")

    @property
    def running(self) -> bool:
        return self._running

    @running.setter
    def running(self, value: bool) -> None:
        if value is True:
            self._running = True
        else:
            self._running = False

    ##### THe program logic
    def clicker(self) -> None:
        while True:
            if self.running is True:
                if self.clicking is True:
                    self.mouse.click(Button.left, 1)
                else:
                    pass
            else:
                break

            delay(self.delay_time)

    def press_func(self, key: Key | KeyCode) -> bool | None:
        if key == self.toggle_key:
            if self.clicking is True:
                self.clicking = False
            else:
                self.clicking = True

        elif key == Key.esc:
            print("Stopping the program")

            if self.running is True:
                self.running = False
            else:
                pass

            return False
        else:
            pass

        return None

    def start(self) -> None:
        with Listener(on_press=self.press_func) as listener:
            listener.join()

class AutoClickerProgram(AutoClicker):
    def __init__(self, toggle_key: KeyCode = KeyCode(char="e"), delay_time: float = 0.08) -> None:
        AutoClicker.__init__(self, toggle_key, delay_time)


if __name__ == "__main__":
    clicker: AutoClickerProgram | None = AutoClickerProgram()

    if clicker is not None:
        clicker.start()
    else:
        print("The program Failed")

