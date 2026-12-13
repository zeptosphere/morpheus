from pymongo import MongoClient
import os

class MongoStoragePlugin:
    def __init__(self, uri, db_name="morpheus_db", collection_name="objects"):
        self.client = MongoClient(uri)
        self.db = self.client[db_name]
        self.collection = self.db[collection_name]

    def list(self, filters=None):
        filters = filters or {}
        return list(self.collection.find(filters, {'_id': 0}))

    def load(self, oid):
        return self.collection.find_one({"@id": oid}, {'_id': 0})

    def save(self, obj):
        self.collection.replace_one({"@id": obj["@id"]}, obj, upsert=True)

    def delete(self, oid):
        self.collection.delete_one({"@id": oid})
