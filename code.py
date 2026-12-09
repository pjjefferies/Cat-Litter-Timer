import time
import analogio
import board
import busio
import alarm
import alarm.pin
import alarm.time
import displayio
import fourwire
import terminalio
import digitalio
import neopixel
import supervisor
from adafruit_datetime import datetime
from adafruit_display_shapes.rect import Rect
from adafruit_display_text import label

# Replace with the driver for your specific 24-pin e-Ink display:
import adafruit_ssd1680

# --- CONFIGURATION ---
TIMER_DURATION_SECONDS: int = 24 * 60 * 60  # Default countdown duration in seconds
UPDATE_SPACING: int = 5 * 60  # Update display every 5 minutes (300 seconds)
LED_ALERT_SPACING = 60  # Time spacing to flash alert LEDs (seconds)
FLASH_COUNT = 10  # Number of LED flashes when time is up
# Do not use GPIO pins 16, 17, 18, 19, 22 or 23 as they are used by the e-Ink displayio
BUTTON_PIN = board.D5  # External button wired to GND
BATTERY_VOLTAGE_PIN = board.A0  # Battery voltage sense pin
WHITE = 0xFFFFFF
BLACK = 0x000000
RED = 0xFF0000

# --- HARDWARE SETUP ---
displayio.release_displays()

# Kill NeoPixel power immediately to save battery
np_power = digitalio.DigitalInOut(board.NEOPIXEL_POWER)
np_power.direction = digitalio.Direction.OUTPUT
np_power.value = False

# Onboard Red LED on D13 for low-power flashing
red_led = digitalio.DigitalInOut(board.D13)
red_led.direction = digitalio.Direction.OUTPUT

# Setup battery voltage sense pin
adc = analogio.AnalogIn(board.A0)

# Initialize 24-pin ThinkInk SPI bus (pins are pre-defined on this board)
# spi = board.SPI()
spi = busio.SPI(board.EPD_SCK, MOSI=board.EPD_MOSI, MISO=None)
epd_cs = board.EPD_CS
epd_dc = board.EPD_DC
epd_reset = board.EPD_RESET
epd_busy = board.EPD_BUSY

display_bus = fourwire.FourWire(
    spi, command=epd_dc, chip_select=epd_cs, reset=epd_reset, baudrate=1000000
)
# Adafruit RP2040 Feather ThinkInk for 24-pin E-Paper Displays [ID:5727]
display = adafruit_ssd1680.SSD1680(
    display_bus,
    width=296,
    height=152,
    busy_pin=epd_busy,
    highlight_color=0xFF0000,
    rotation=270,
)


def read_battery_percentage() -> tuple[int, bool]:
    # ADC is 16-bit (0-65535); multiply by 3.3V reference and 2x for the 1:1 divider
    battery_voltage: float = (adc.value / 65535) * 3.3 * 2
    print(f"Battery voltage: {battery_voltage:.4f}V")
    if battery_voltage >= 3.6:
        battery_percentage: int = int(
            -208.33 * battery_voltage**3
            + 2416.7 * battery_voltage**2
            - 9174.7 * battery_voltage
            + 11439
        )
    else:
        battery_percentage = int(
            83.333 * battery_voltage**2 - 541.67 * battery_voltage + 880
        )
    if battery_percentage < 20:
        print(f"Battery low: {battery_percentage}%")
        battery_low: bool = True
    else:
        battery_low = False
    print(f"Battery percentage: {battery_percentage}%")
    return (
        max(0, min(100, battery_percentage)),
        battery_low,
    )  # Clamp to 0-100% and return low battery status


def update_timer_screen(remaining_minutes: int):
    """Draws text to the e-Ink display and waits for refresh to complete."""
    remaining_hours = remaining_minutes // 60
    remaining_mins = remaining_minutes % 60
    print(
        f"Updating timer screen: {remaining_hours:02d}:{remaining_mins:02d}, remaining_minutes={remaining_minutes}"
    )
    group = displayio.Group()

    # White background
    bg_bitmap = displayio.Bitmap(display.width, display.height, 1)
    bg_palette = displayio.Palette(1)
    bg_palette[0] = WHITE
    group.append(displayio.TileGrid(bg_bitmap, pixel_shader=bg_palette))

    # First Line of text
    first_label_line_1 = label.Label(
        terminalio.FONT,
        text=f"Remaining Time Until",
        color=BLACK,
        scale=2,
    )
    first_label_line_1.anchor_point = (0.5, 0.1)
    first_label_line_1.anchored_position = (display.width // 2, 5)
    group.append(first_label_line_1)

    first_label_line_2 = label.Label(
        terminalio.FONT,
        text=f"Litter Box Cleaning",
        color=BLACK,
        scale=2,
    )
    first_label_line_2.anchor_point = (0.5, 0.1)
    first_label_line_2.anchored_position = (display.width // 2, 30)
    group.append(first_label_line_2)

    second_label = label.Label(
        terminalio.FONT,
        text=f"{remaining_hours:02d}:{remaining_mins:02d}",
        color=BLACK,
        scale=4,
    )
    second_label.anchor_point = (0.5, 0.5)
    second_label.anchored_position = (display.width // 2, int(display.height * 0.55))
    group.append(second_label)

    # Subtext instruction
    sub_label = label.Label(
        terminalio.FONT, text="Press button to reset", color=RED, scale=2
    )
    sub_label.anchor_point = (0.1, 0.9)
    sub_label.anchored_position = (30, display.height - 10)
    group.append(sub_label)

    # Battery Charge Label
    battery_label = label.Label(terminalio.FONT, text="Batt.", color=BLACK, scale=1)
    battery_label.anchor_point = (0.9, 0.9)
    battery_label.anchored_position = (display.width - 5, display.height - 15)
    group.append(battery_label)

    # Battery Charge Percentage
    battery_percentage, battery_low = read_battery_percentage()
    if battery_low:
        battery_level_color = RED
    else:
        battery_level_color = BLACK
    battery_level = label.Label(
        terminalio.FONT,
        text=f"{battery_percentage}%",
        color=battery_level_color,
        scale=1,
    )
    battery_level.anchor_point = (0.9, 0.9)
    battery_level.anchored_position = (display.width - 10, display.height - 5)
    group.append(battery_level)

    rect = Rect(
        display.width - 37, display.height - 28, 37, 28, fill=None, outline=BLACK
    )
    group.append(rect)

    display.root_group = group
    # # Respect minimum refresh interval required by e-Ink controllers
    time.sleep(display.time_to_refresh + 0.1)
    display.refresh()
    while display.busy:
        time.sleep(0.1)


def times_up_screen():
    """Draws text to the e-Ink display and waits for refresh to complete."""
    print("Displaying 'TIME IS UP!' screen.")
    group = displayio.Group()

    # Red background
    bg_bitmap = displayio.Bitmap(display.width, display.height, 1)
    bg_palette = displayio.Palette(1)
    bg_palette[0] = RED
    group.append(displayio.TileGrid(bg_bitmap, pixel_shader=bg_palette))

    # First Line of text
    first_label = label.Label(terminalio.FONT, text="TIME IS UP!", color=WHITE, scale=2)
    first_label.anchor_point = (0.5, 0.1)
    first_label.anchored_position = (display.width // 2, 10)
    group.append(first_label)

    # Second Line of text
    second_label = label.Label(
        terminalio.FONT, text="Clean Litter Boxes", color=WHITE, scale=2
    )
    second_label.anchor_point = (0.5, 0.5)
    second_label.anchored_position = (display.width // 2, display.height // 2)
    group.append(second_label)

    # Third Line of text
    third_label = label.Label(
        terminalio.FONT, text="Press button to restart", color=WHITE, scale=1
    )
    third_label.anchor_point = (0.5, 0.9)
    third_label.anchored_position = (display.width // 2, display.height - 10)
    group.append(third_label)

    display.root_group = group
    # # Respect minimum refresh interval required by e-Ink controllers
    time.sleep(display.time_to_refresh + 0.1)
    display.refresh()
    while display.busy:
        time.sleep(0.1)


def flash_alert():
    """Flashes both the red D13 LED and bright NeoPixel to signal completion."""
    np_power.value = True
    pixel = neopixel.NeoPixel(board.NEOPIXEL, 1, brightness=0.5)

    for _ in range(FLASH_COUNT):
        red_led.value = True

        pixel[0] = (255, 0, 0)
        time.sleep(0.25)
        red_led.value = False
        pixel[0] = (0, 0, 0)
        time.sleep(0.25)

    pixel.deinit()
    np_power.value = False


# --- MAIN TIMER LOOP ---
# remaining_minutes = TIMER_MINUTES
remaining_duration_seconds: int = TIMER_DURATION_SECONDS
start_time: int = int(time.time())

while remaining_duration_seconds > 0:
    update_timer_screen(remaining_minutes=remaining_duration_seconds // 60)
    print(f"{time.time()=}")
    print(f"{datetime.fromtimestamp(time.time())}")
    print(f"Remaining minutes: {remaining_duration_seconds // 60}")

    # Configure wake triggers: 60 seconds OR button press (active low)
    time_alarm: alarm.time.TimeAlarm = alarm.time.TimeAlarm(monotonic_time=time.monotonic() + UPDATE_SPACING)
    pin_alarm: alarm.pin.PinAlarm = alarm.pin.PinAlarm(pin=BUTTON_PIN, value=False, pull=True)

    # Light sleep preserves RAM and variables while lowering current draw
    triggered = alarm.light_sleep_until_alarms(time_alarm, pin_alarm)

    if isinstance(triggered, alarm.pin.PinAlarm):
        # Button pressed: reset countdown and debounce
        remaining_duration_seconds = TIMER_DURATION_SECONDS
        time.sleep(0.3)
        print("Button pressed: Resetting countdown timer.")
    else:
        # UPDATE_SPACING time elapsed
        time_elapsed: int = int(time.time()) - start_time
        remaining_duration_seconds = TIMER_DURATION_SECONDS - time_elapsed
        print(f"Countdown timer decremented by {time_elapsed // 60} minute(s).")

# --- TIMER EXPIRED ---
times_up_screen()
flash_alert()

# Enter light sleep waking periodically to flash LEDs until button is pressed.
while True:
    # Configure wake triggers: 60 seconds OR button press (active low)
    time_alarm = alarm.time.TimeAlarm(
        monotonic_time=time.monotonic() + LED_ALERT_SPACING
    )
    pin_alarm = alarm.pin.PinAlarm(pin=BUTTON_PIN, value=False, pull=True)

    # Light sleep preserves RAM and variables while lowering current draw
    triggered: alarm.wake_alarm = alarm.light_sleep_until_alarms(time_alarm, pin_alarm)

    if isinstance(triggered, alarm.pin.PinAlarm):
        # Button pressed: restart code.py
        print("Button pressed: Restarting code.py.")
        supervisor.reload()
    else:
        # 60 seconds elapsed: flash alert LEDs
        print("Flashing alert LEDs.")
        flash_alert()
