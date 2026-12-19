"""Check the installed local stdio process and tool catalog."""

import json

from thinkroom.verification import verify_process

print(json.dumps(verify_process(), sort_keys=True))
