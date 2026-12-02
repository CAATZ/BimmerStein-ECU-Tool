"""A formatted operator message retains its original text for logs and existing callers."""
import re

_FIELD = re.compile(r"\{(\d+)\}")


def substitute(template, arguments):
    return _FIELD.sub(lambda match: arguments[int(match.group(1))], template)


class OperatorText(str):
    def __new__(cls, template, *values):
        # An explicitly marked argument retains its source when the outer message is translated.
        arguments = tuple(value if isinstance(value, OperatorText) else str(value) for value in values)
        message = super().__new__(cls, substitute(template, arguments))
        message.template = template
        message.arguments = arguments
        return message
