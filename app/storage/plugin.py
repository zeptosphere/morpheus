from abc import ABC, abstractmethod

class StoragePlugin(ABC):
    @abstractmethod
    def load(self, id: str): pass
    @abstractmethod
    def save(self, obj): pass
    @abstractmethod
    def delete(self, id: str): pass
    @abstractmethod
    def list(self, filters=None): pass
    @abstractmethod
    def exists(self, id: str): pass
