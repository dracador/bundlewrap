from ..exceptions import MetadataUnavailable
from ..metadata import METADATA_TYPES, deepcopy_metadata, validate_metadata, value_at_key_path
from .dicts import ATOMIC_TYPES, map_dict_keys, merge_dict


UNMERGEABLE = tuple(METADATA_TYPES) + tuple(ATOMIC_TYPES.values())

# Sentinel stored in the get() cache when a path resolved to
# MetadataUnavailable, so we can re-raise without recomputing.
_CACHE_MISS = object()


class Metastack:
    """
    Holds a number of metadata layers. When laid on top of one another,
    these layers form complete metadata for a node. Each layer comes
    from one particular source of metadata: a bundle default, a group,
    the node itself, or a metadata reactor. Metadata reactors are unique
    in their ability to revise their own layer each time they are run.
    """

    def __init__(self):
        self._partitions = (
            # We rely heavily on insertion order in these dicts.
            {},  # node/groups
            {},  # reactors
            {},  # defaults
        )
        self._cached_partitions = {}
        # Memoizes the merged result of get(path) until any layer or
        # pre-merged partition changes. Cleared on every set_layer,
        # pop_layer, and cache_partition so a stale entry can never
        # outlive its source data.
        self._get_cache = {}

    def get(self, path):
        """
        Get the value at the given path, merging all layers together.
        """
        if not isinstance(path, tuple):
            path = tuple(path)

        try:
            cached = self._get_cache[path]
        except KeyError:
            pass
        else:
            if cached is _CACHE_MISS:
                raise MetadataUnavailable(path)
            return deepcopy_metadata(cached)

        result = None
        undef = True

        for part_index, partition in enumerate(self._partitions):
            # prefer cached partitions if available
            partition = self._cached_partitions.get(part_index, partition)
            for layer in reversed(partition.values()):
                try:
                    value = value_at_key_path(layer, path)
                except MetadataUnavailable:
                    pass
                else:
                    if undef:
                        # First time we see anything. If we can't merge
                        # it anyway, then return early.
                        if isinstance(value, UNMERGEABLE):
                            self._get_cache[path] = value
                            return deepcopy_metadata(value)
                        result = {'data': value}
                        undef = False
                    else:
                        result = merge_dict({'data': value}, result)

        if undef:
            self._get_cache[path] = _CACHE_MISS
            raise MetadataUnavailable(path)
        else:
            merged = result['data']
            self._get_cache[path] = merged
            return deepcopy_metadata(merged)

    def as_dict(self, partitions=None):
        final_dict = {}

        if partitions is None:
            partitions = tuple(range(len(self._partitions)))
        else:
            partitions = sorted(partitions)

        for part_index in partitions:
            # prefer cached partitions if available
            partition = self._cached_partitions.get(part_index, self._partitions[part_index])
            for layer in reversed(list(partition.values())):
                final_dict = merge_dict(layer, final_dict)

        return final_dict

    def as_blame(self):
        keymap = map_dict_keys(self.as_dict())
        blame = {}
        for path in keymap:
            for partition in self._partitions:
                for identifier, layer in partition.items():
                    try:
                        value_at_key_path(layer, path)
                    except MetadataUnavailable:
                        pass
                    else:
                        blame.setdefault(path, []).append(identifier)
        return blame

    def pop_layer(self, partition_index, identifier):
        self._get_cache.clear()
        try:
            return self._partitions[partition_index].pop(identifier)
        except (KeyError, IndexError):
            return {}

    def set_layer(self, partition_index, identifier, new_layer):
        validate_metadata(new_layer)
        self._get_cache.clear()
        self._partitions[partition_index][identifier] = new_layer

    def cache_partition(self, partition_index):
        self._get_cache.clear()
        self._cached_partitions[partition_index] = {
            'merged layers': self.as_dict(partitions=[partition_index]),
        }
