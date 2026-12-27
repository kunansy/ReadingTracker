"""The clock of the controllers: a test overrides the dependency, not the handler."""

import datetime as dt
from typing import Annotated

from fastapi import Depends

from tracker.common import database


type Now = Annotated[dt.datetime, Depends(database.utcnow)]
type Today = Annotated[dt.date, Depends(database.utc_today)]
