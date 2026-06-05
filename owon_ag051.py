from __future__ import annotations

import argparse
import time
from dataclasses import dataclass
from typing import Optional

try:
    import serial   
except ImportError:   
    serial = None

try:
    import usb.core   
    import usb.util   
    from usb.backend import libusb0, libusb1   
except ImportError:   
    usb = None
    libusb0 = None
    libusb1 = None
else:
    usb = __import__("usb")


DEFAULT_USB_VID = 0x5345
DEFAULT_USB_PID = 0x1234


class TransportError(RuntimeError):
    pass


class BaseTransport:
    def open(self) -> None:
        raise NotImplementedError

    def close(self) -> None:
        raise NotImplementedError

    def write_line(self, command: str) -> None:
        raise NotImplementedError

    def read_line(self) -> str:
        raise NotImplementedError
    
    def clear_input_buffer(self) -> None:
        """Limpiar datos de búfer."""
        pass


class SerialTransport(BaseTransport):
    def __init__(self, port: str, baudrate: int = 9600, timeout: float = 2.0) -> None:
        if serial is None:
            raise TransportError("pyserial no está instalado")
        self.port = port
        self.baudrate = baudrate
        self.timeout = timeout
        self._serial = None

    def open(self) -> None:
        self._serial = serial.Serial(
            port=self.port,
            baudrate=self.baudrate,
            bytesize=8,
            parity="N",
            stopbits=1,
            timeout=self.timeout,
            write_timeout=self.timeout,
        )
        self._serial.reset_input_buffer()

    def close(self) -> None:
        if self._serial is not None:
            self._serial.close()
            self._serial = None

    def write_line(self, command: str) -> None:
        if self._serial is None:
            raise TransportError("El transporte serial está cerrado")
        payload = (command.rstrip() + "\n").encode("ascii", errors="strict")
        self._serial.write(payload)
        self._serial.flush()

    def read_line(self) -> str:
        if self._serial is None:
            raise TransportError("El transporte serial está cerrado")
        response = self._serial.read_until(b"\n")
        if not response:
            raise TransportError("Tiempo de espera agotado al leer del serial")
        return response.decode("ascii", errors="replace").strip()
    
    def clear_input_buffer(self) -> None:
        """Limpiar datos de búfer."""
        if self._serial is not None:
            self._serial.reset_input_buffer()


class UsbBulkTransport(BaseTransport):
    def __init__(self, vendor_id: int = DEFAULT_USB_VID, product_id: int = DEFAULT_USB_PID, timeout: float = 2.0) -> None:
        if usb is None:
            raise TransportError("pyusb no está instalado")
        self.vendor_id = vendor_id
        self.product_id = product_id
        self.timeout = timeout
        self._device = None
        self._interface_number: Optional[int] = None
        self._out_endpoint = None
        self._in_endpoint = None
        self._read_buffer = bytearray()

    @staticmethod
    def _load_backend():
        if libusb0 is not None:
            backend = libusb0.get_backend()
            if backend is not None:
                return backend
        if libusb1 is not None:
            backend = libusb1.get_backend()
            if backend is not None:
                return backend
        raise TransportError("Falta backend USB; instala libusb0.dll o libusb-1.0.dll")

    def open(self) -> None:
        backend = self._load_backend()
        self._device = usb.core.find(backend=backend, idVendor=self.vendor_id, idProduct=self.product_id)    
        if self._device is None:
            raise TransportError(f"Dispositivo 0x{self.vendor_id:04x}:0x{self.product_id:04x} no encontrado. ¿Está conectado el equipo?")

        try:
            self._device.set_configuration()
        except usb.core.USBError:    
            pass

        configuration = self._device.get_active_configuration()
        found = self._find_bulk_interface(configuration)
        if found is None:
            raise TransportError("No se encontraron puntos de acceso bulk IN/OUT en el dispositivo")

        self._interface_number, self._out_endpoint, self._in_endpoint = found
        try:
            if self._device.is_kernel_driver_active(self._interface_number):    
                self._device.detach_kernel_driver(self._interface_number)    
        except Exception:
            pass

        usb.util.claim_interface(self._device, self._interface_number)    
        self._read_buffer.clear()
        time.sleep(0.1)

    def close(self) -> None:
        if self._device is not None and self._interface_number is not None:
            try:
                usb.util.release_interface(self._device, self._interface_number)    
            except Exception:
                pass
            usb.util.dispose_resources(self._device)    
        self._device = None
        self._interface_number = None
        self._out_endpoint = None
        self._in_endpoint = None
        self._read_buffer.clear()

    @staticmethod
    def _find_bulk_interface(configuration):
        for interface in configuration:
            out_endpoint = None
            in_endpoint = None
            for endpoint in interface:
                if usb.util.endpoint_type(endpoint.bmAttributes) != usb.util.ENDPOINT_TYPE_BULK:    
                    continue
                direction = usb.util.endpoint_direction(endpoint.bEndpointAddress)    
                if direction == usb.util.ENDPOINT_OUT:    
                    out_endpoint = endpoint
                elif direction == usb.util.ENDPOINT_IN:    
                    in_endpoint = endpoint
            if out_endpoint is not None and in_endpoint is not None:
                return interface.bInterfaceNumber, out_endpoint, in_endpoint
        return None

    def write_line(self, command: str) -> None:
        if self._device is None or self._out_endpoint is None:
            raise TransportError("El transporte USB está cerrado")
        payload = (command.rstrip() + "\n").encode("ascii", errors="strict")
        self._device.write(self._out_endpoint.bEndpointAddress, payload, timeout=int(self.timeout * 1000))    

    def read_line(self) -> str:
        if self._device is None or self._in_endpoint is None:
            raise TransportError("El transporte USB está cerrado")

        newline_index = self._read_buffer.find(b"\n")
        while newline_index == -1:
            chunk = self._device.read(    
                self._in_endpoint.bEndpointAddress,
                self._in_endpoint.wMaxPacketSize,
                timeout=int(self.timeout * 1000),
            )
            self._read_buffer.extend(bytes(chunk))
            newline_index = self._read_buffer.find(b"\n")

        line = bytes(self._read_buffer[: newline_index + 1])
        del self._read_buffer[: newline_index + 1]
        return line.decode("ascii", errors="replace").strip()
    
    def clear_input_buffer(self) -> None:
        """Limpia datos del búfer de entrada y del endpoint USB."""
        if self._device is None or self._in_endpoint is None:
            return
        
        self._read_buffer.clear()
        
        try:
            while True:
                chunk = self._device.read(    
                    self._in_endpoint.bEndpointAddress,
                    self._in_endpoint.wMaxPacketSize,
                    timeout=50,
                )
                if not chunk:
                    break
        except usb.core.USBError:    
            pass


class MockTransport(BaseTransport):
    def __init__(self) -> None:
        self._last_command = ""

    def open(self) -> None:
        return None

    def close(self) -> None:
        return None

    def write_line(self, command: str) -> None:
        self._last_command = command

    def read_line(self) -> str:
        if self._last_command.strip().endswith("?"):
            if self._last_command.strip().upper() == "*IDN?":
                return "OWON,AG051,MOCK,0.0"
            return "MOCK"
        return "->"


@dataclass
class AG051Client:
    transport: BaseTransport
    _first_command: bool = True

    def __enter__(self) -> "AG051Client":
        self.transport.open()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.transport.close()

    def transaction(self, command: str) -> str:
        max_attempts = 2 if self._first_command else 1
        self._first_command = False
        
        for attempt in range(max_attempts):
            try:
                self.transport.clear_input_buffer()
                time.sleep(0.05)
                
                self.transport.write_line(command)
                time.sleep(0.1)
                
                response = self.transport.read_line()
                if response and response != "":
                    return response
            except Exception:
                if attempt == max_attempts - 1:
                    raise
                time.sleep(0.1)
        
        self.transport.write_line(command)
        time.sleep(0.1)
        return self.transport.read_line()

    def query(self, command: str) -> str:
        return self.transaction(command)

    def write(self, command: str) -> str:
        return self.transaction(command)

    def idn(self) -> str:
        return self.query("*IDN?")

    def select_channel(self, channel: str) -> str:
        return self.write(f":CHAN {channel.upper()}")

    def enable_output(self, channel: str, enabled: bool = True) -> str:
        state = "ON" if enabled else "OFF"
        return self.write(f":CHAN:{channel.upper()} {state}")

    def current_channel(self) -> str:
        return self.query(":CHAN?")

    def current_function(self) -> str:
        return self.query(":FUNC?")

    def channel_output_state(self, channel: str) -> str:
        return self.query(f":CHAN:{channel.upper()}?")

    def query_current_parameters(self) -> list[str]:
        channel = self.current_channel().strip().upper()
        time.sleep(0.15)
        function = self.current_function().strip().upper()
        time.sleep(0.15)
        lines = [f"Canal actual: {channel}", f"Función actual: {function}"]

        if channel in ("CH1", "CH2"):
            time.sleep(0.15)
            lines.append(f"{channel} output: {self.channel_output_state(channel)}")

        time.sleep(0.15)
        lines.append(f"Carga: {self.query(':FUNC:SINE:LOAD?')}")

        if function.startswith("SINE"):
            time.sleep(0.15)
            lines.append(f"Frecuencia: {self.query(':FUNC:SINE:FREQ?')}")
            time.sleep(0.15)
            lines.append(f"Amplitud: {self.query(':FUNC:SINE:AMPL?')}")
            time.sleep(0.15)
            lines.append(f"Desplazamiento: {self.query(':FUNC:SINE:OFFS?')}")
        elif function.startswith("SQU"):
            time.sleep(0.15)
            lines.append(f"Frecuencia: {self.query(':FUNC:SQU:FREQ?')}")
            time.sleep(0.15)
            lines.append(f"Amplitud: {self.query(':FUNC:SQU:AMPL?')}")
            time.sleep(0.15)
            lines.append(f"Desplazamiento: {self.query(':FUNC:SQU:OFFS?')}")
            time.sleep(0.15)
            lines.append(f"Ciclo de trabajo: {self.query(':FUNC:SQU:DTYC?')}")
        elif function.startswith("RAMP"):
            time.sleep(0.15)
            lines.append(f"Frecuencia: {self.query(':FUNC:RAMP:FREQ?')}")
            time.sleep(0.15)
            lines.append(f"Amplitud: {self.query(':FUNC:RAMP:AMPL?')}")
            time.sleep(0.15)
            lines.append(f"Desplazamiento: {self.query(':FUNC:RAMP:OFFS?')}")
            time.sleep(0.15)
            lines.append(f"Simetría: {self.query(':FUNC:RAMP:SYMM?')}")
        elif function.startswith("PUL"):
            time.sleep(0.15)
            lines.append(f"Frecuencia: {self.query(':FUNC:PULS:FREQ?')}")
            time.sleep(0.15)
            lines.append(f"Amplitud: {self.query(':FUNC:PULS:AMPL?')}")
            time.sleep(0.15)
            lines.append(f"Desplazamiento: {self.query(':FUNC:PULS:OFFS?')}")
            time.sleep(0.15)
            lines.append(f"Ciclo de trabajo: {self.query(':FUNC:PULS:DTYC?')}")
            time.sleep(0.15)
            lines.append(f"Ancho de pulso: {self.query(':FUNC:PULS:WIDT?')}")
        elif function.startswith("ARB"):
            time.sleep(0.15)
            lines.append(f"Frecuencia: {self.query(':FUNC:ARB:FREQ?')}")
            time.sleep(0.15)
            lines.append(f"Amplitud: {self.query(':FUNC:ARB:AMPL?')}")
            time.sleep(0.15)
            lines.append(f"Desplazamiento: {self.query(':FUNC:ARB:OFFS?')}")
            time.sleep(0.15)
            lines.append(f"Onda incorporada: {self.query(':FUNC:ARB:BUIL?')}")
            time.sleep(0.15)
            lines.append(f"Onda de archivo: {self.query(':FUNC:ARB:FILE?')}")
        else:
            time.sleep(0.15)
            lines.append(f"Frecuencia: {self.query(':FUNC:FREQ?')}")
            time.sleep(0.15)
            lines.append(f"Amplitud: {self.query(':FUNC:AMPL?')}")
            time.sleep(0.15)
            lines.append(f"Desplazamiento: {self.query(':FUNC:OFFS?')}")

        return lines

    def configure_sine(
        self,
        channel: str,
        frequency: float,
        amplitude: float,
        offset: float = 0.0,
        load: str = "OFF",
        output_enabled: bool = True,
    ) -> list[str]:
        responses = [self.select_channel(channel)]
        responses.append(self.write(f":FUNC:SINE:LOAD {load}"))
        responses.append(self.write(f":FUNC:SINE:FREQ {frequency:g}"))
        responses.append(self.write(f":FUNC:SINE:AMPL {amplitude:g}"))
        responses.append(self.write(f":FUNC:SINE:OFFS {offset:g}"))
        responses.append(self.enable_output(channel, output_enabled))
        return responses

    def configure_square(
        self,
        channel: str,
        frequency: float,
        amplitude: float,
        duty_cycle: float = 50.0,
        offset: float = 0.0,
        load: str = "OFF",
        output_enabled: bool = True,
    ) -> list[str]:
        responses = [self.select_channel(channel)]
        responses.append(self.write(":FUNC SQUARE"))
        responses.append(self.write(f":FUNC:SINE:LOAD {load}"))
        responses.append(self.write(f":FUNC:SQU:FREQ {frequency:g}"))
        responses.append(self.write(f":FUNC:SQU:AMPL {amplitude:g}"))
        responses.append(self.write(f":FUNC:SQU:OFFS {offset:g}"))
        responses.append(self.write(f":FUNC:SQU:DTYC {duty_cycle:g}"))
        responses.append(self.enable_output(channel, output_enabled))
        return responses

    def configure_ramp(
        self,
        channel: str,
        frequency: float,
        amplitude: float,
        symmetry: float = 50.0,
        offset: float = 0.0,
        load: str = "OFF",
        output_enabled: bool = True,
    ) -> list[str]:
        responses = [self.select_channel(channel)]
        responses.append(self.write(":FUNC RAMP"))
        responses.append(self.write(f":FUNC:SINE:LOAD {load}"))
        responses.append(self.write(f":FUNC:RAMP:FREQ {frequency:g}"))
        responses.append(self.write(f":FUNC:RAMP:AMPL {amplitude:g}"))
        responses.append(self.write(f":FUNC:RAMP:OFFS {offset:g}"))
        responses.append(self.write(f":FUNC:RAMP:SYMM {symmetry:g}"))
        responses.append(self.enable_output(channel, output_enabled))
        return responses

    def configure_arb_builtin(
        self,
        channel: str,
        waveform: str,
        frequency: float,
        amplitude: float,
        offset: float = 0.0,
        load: str = "OFF",
        output_enabled: bool = True,
    ) -> list[str]:
        responses = [self.select_channel(channel)]
        responses.append(self.write(":FUNC ARB"))
        responses.append(self.write(f":FUNC:SINE:LOAD {load}"))
        responses.append(self.write(f":FUNC:ARB:FREQ {frequency:g}"))
        responses.append(self.write(f":FUNC:ARB:AMPL {amplitude:g}"))
        responses.append(self.write(f":FUNC:ARB:OFFS {offset:g}"))
        responses.append(self.write(f":FUNC:ARB:BUIL {waveform}"))
        responses.append(self.enable_output(channel, output_enabled))
        return responses


def parse_number(value: str) -> float:
    value = value.strip()
    suffix_map = {"k": "e3", "M": "e6", "m": "e-3", "u": "e-6"}
    if value and value[-1] in suffix_map:
        value = value[:-1] + suffix_map[value[-1]]
    return float(value)


def create_transport(args: argparse.Namespace) -> BaseTransport:
    transport = args.transport.lower()
    if transport == "mock":
        return MockTransport()
    if transport == "usb":
        return UsbBulkTransport(args.usb_vid, args.usb_pid, args.timeout)
    if transport == "serial":
        if not args.port:
            raise TransportError("serial transport requires --port")
        return SerialTransport(args.port, args.baudrate, args.timeout)
    raise TransportError(f"unsupported transport: {args.transport}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Control de generador OWON AG051 por SCPI")
    parser.add_argument("--transport", choices=("usb", "serial", "mock"), default="usb")
    parser.add_argument("--timeout", type=float, default=2.0)
    parser.add_argument("--usb-vid", type=lambda text: int(text, 0), default=DEFAULT_USB_VID)
    parser.add_argument("--usb-pid", type=lambda text: int(text, 0), default=DEFAULT_USB_PID)
    parser.add_argument("--port", help="puerto serie para el transporte serial opcional")
    parser.add_argument("--baudrate", type=int, default=9600)

    subparsers = parser.add_subparsers(dest="command", required=False)

    subparsers.add_parser("idn", help="Solicitar identificación del equipo")

    send_parser = subparsers.add_parser("send", help="enviar un comando SCPI crudo")
    send_parser.add_argument("scpi")

    sine_parser = subparsers.add_parser("sine", help="configurar una onda senoidal")
    sine_parser.add_argument("--channel", default="CH1")
    sine_parser.add_argument("--frequency", required=True, type=parse_number)
    sine_parser.add_argument("--amplitude", required=True, type=parse_number)
    sine_parser.add_argument("--offset", type=parse_number, default=0.0)
    sine_parser.add_argument("--load", default="OFF")
    sine_parser.add_argument("--disable-output", action="store_true")

    square_parser = subparsers.add_parser("square", help="configurar una onda cuadrada")
    square_parser.add_argument("--channel", default="CH1")
    square_parser.add_argument("--frequency", required=True, type=parse_number)
    square_parser.add_argument("--amplitude", required=True, type=parse_number)
    square_parser.add_argument("--duty-cycle", type=parse_number, default=50.0)
    square_parser.add_argument("--offset", type=parse_number, default=0.0)
    square_parser.add_argument("--load", default="OFF")
    square_parser.add_argument("--disable-output", action="store_true")

    ramp_parser = subparsers.add_parser("ramp", help="configurar una onda de rampa")
    ramp_parser.add_argument("--channel", default="CH1")
    ramp_parser.add_argument("--frequency", required=True, type=parse_number)
    ramp_parser.add_argument("--amplitude", required=True, type=parse_number)
    ramp_parser.add_argument("--symmetry", type=parse_number, default=50.0)
    ramp_parser.add_argument("--offset", type=parse_number, default=0.0)
    ramp_parser.add_argument("--load", default="OFF")
    ramp_parser.add_argument("--disable-output", action="store_true")

    arb_parser = subparsers.add_parser("arb", help="configurar una onda arbitraria")
    arb_parser.add_argument("--channel", default="CH1")
    arb_parser.add_argument("--waveform", required=True, help="nombre o número de onda arbitraria")
    arb_parser.add_argument("--frequency", required=True, type=parse_number)
    arb_parser.add_argument("--amplitude", required=True, type=parse_number)
    arb_parser.add_argument("--offset", type=parse_number, default=0.0)
    arb_parser.add_argument("--load", default="OFF")
    arb_parser.add_argument("--disable-output", action="store_true")

    subparsers.add_parser("status", help="solicitar parámetros actuales del equipo")

    subparsers.add_parser("menu", help="abrir un menú interactivo")

    parser.set_defaults(command="menu")

    return parser


def execute_command(client: AG051Client, args: argparse.Namespace):
    if args.command == "idn":
        return client.idn()
    if args.command == "send":
        return client.write(args.scpi)
    if args.command == "sine":
        return client.configure_sine(
            channel=args.channel,
            frequency=args.frequency,
            amplitude=args.amplitude,
            offset=args.offset,
            load=args.load,
            output_enabled=not args.disable_output,
        )
    if args.command == "square":
        return client.configure_square(
            channel=args.channel,
            frequency=args.frequency,
            amplitude=args.amplitude,
            duty_cycle=args.duty_cycle,
            offset=args.offset,
            load=args.load,
            output_enabled=not args.disable_output,
        )
    if args.command == "ramp":
        return client.configure_ramp(
            channel=args.channel,
            frequency=args.frequency,
            amplitude=args.amplitude,
            symmetry=args.symmetry,
            offset=args.offset,
            load=args.load,
            output_enabled=not args.disable_output,
        )
    if args.command == "arb":
        return client.configure_arb_builtin(
            channel=args.channel,
            waveform=args.waveform,
            frequency=args.frequency,
            amplitude=args.amplitude,
            offset=args.offset,
            load=args.load,
            output_enabled=not args.disable_output,
        )
    if args.command == "status":
        return client.query_current_parameters()
    if args.command == "menu":
        run_terminal_menu(client)
        return None
    raise TransportError(f"unsupported command: {args.command}")


def prompt_text(label: str, default: Optional[str] = None) -> str:
    suffix = f" [{default}]" if default is not None else ""
    value = input(f"{label}{suffix}: ").strip()
    if value:
        return value
    if default is not None:
        return default
    raise TransportError(f"{label} is required")


def prompt_float(label: str, default: Optional[float] = None) -> float:
    while True:
        default_text = None if default is None else f"{default:g}"
        value = prompt_text(label, default_text)
        try:
            return parse_number(value)
        except ValueError:
            print("Ingresa un número, por ejemplo 2.5 o 20k.")


def prompt_yes_no(label: str, default: bool = True) -> bool:
    default_text = "Y/n" if default else "y/N"
    while True:
        value = input(f"{label} ({default_text}): ").strip().lower()
        if not value:
            return default
        if value in ("y", "yes", "1", "on", "true"):
            return True
        if value in ("n", "no", "0", "off", "false"):
            return False
        print("Ingresa y o n.")


def run_terminal_menu(client: AG051Client) -> None:
    actions = {
        "1": "Solicitar identificación del equipo",
        "2": "Enviar comando SCPI crudo",
        "3": "Configurar onda senoidal",
        "4": "Configurar onda cuadrada",
        "5": "Configurar onda de rampa",
        "6": "Configurar onda arbitraria",
        "7": "Habilitar o deshabilitar salida del canal",
        "8": "Consultar parámetros actuales",
        "9": "Salir",
    }

    while True:
        print()
        print("Menú OWON AG051")
        for key, label in actions.items():
            print(f"  {key}. {label}")

        choice = input("Selecciona una acción: ").strip()
        # Clear USB buffer at the start of each menu action to prevent response desynchronization
        client.transport.clear_input_buffer()
        time.sleep(0.05)
        
        if choice == "1":
            print(client.idn())
        elif choice == "2":
            command = prompt_text("Comando SCPI")
            print(client.write(command))
        elif choice == "3":
            channel = prompt_text("Canal", "CH1")
            frequency = prompt_float("Frecuencia (Hz)")
            amplitude = prompt_float("Amplitud (Vpp)")
            offset = prompt_float("Desplazamiento (V)", 0.0)
            load = prompt_text("Ciclo", "OFF")
            enabled = prompt_yes_no("Habilitar salida", True)
            for line in client.configure_sine(channel, frequency, amplitude, offset, load, enabled):
                print(line)
        elif choice == "4":
            channel = prompt_text("Canal", "CH1")
            frequency = prompt_float("Frecuencia (Hz)")
            amplitude = prompt_float("Amplitud (Vpp)")
            duty_cycle = prompt_float("Ciclo de trabajo (%)", 50.0)
            offset = prompt_float("Desplazamiento (V)", 0.0)
            load = prompt_text("Ciclo", "OFF")
            enabled = prompt_yes_no("Habilitar salida", True)
            for line in client.configure_square(channel, frequency, amplitude, duty_cycle, offset, load, enabled):
                print(line)
        elif choice == "5":
            channel = prompt_text("Canal", "CH1")
            frequency = prompt_float("Frecuencia (Hz)")
            amplitude = prompt_float("Amplitud (Vpp)")
            symmetry = prompt_float("Simetría (%)", 50.0)
            offset = prompt_float("Desplazamiento (V)", 0.0)
            load = prompt_text("Ciclo", "OFF")
            enabled = prompt_yes_no("Habilitar salida", True)
            for line in client.configure_ramp(channel, frequency, amplitude, symmetry, offset, load, enabled):
                print(line)
        elif choice == "6":
            channel = prompt_text("Canal", "CH1")
            waveform = prompt_text("Nombre o número de onda", "ExpRise")
            frequency = prompt_float("Frecuencia (Hz)")
            amplitude = prompt_float("Amplitud (Vpp)")
            offset = prompt_float("Desplazamiento (V)", 0.0)
            load = prompt_text("Ciclo", "OFF")
            enabled = prompt_yes_no("Habilitar salida", True)
            for line in client.configure_arb_builtin(channel, waveform, frequency, amplitude, offset, load, enabled):
                print(line)
        elif choice == "7":
            channel = prompt_text("Canal", "CH1")
            enabled = prompt_yes_no("Habilitar salida", True)
            print(client.enable_output(channel, enabled))
        elif choice == "8":
            for line in client.query_current_parameters():
                print(line)
        elif choice == "9":
            return
        else:
            print("Elige un número de menú del 1 al 9.")


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    transport = create_transport(args)
    with AG051Client(transport) as client:
        result = execute_command(client, args)
        if isinstance(result, str):
            print(result)
        else:
            if result is not None:
                for line in result:
                    print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())