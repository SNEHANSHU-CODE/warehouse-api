from django.contrib import admin

from warehouse.models import (
    DailyOccupancySnapshot,
    MovementLog,
    Pallet,
    Shuttle,
    StorageLocation,
)

admin.site.register(StorageLocation)
admin.site.register(Pallet)
admin.site.register(Shuttle)
admin.site.register(MovementLog)
admin.site.register(DailyOccupancySnapshot)
