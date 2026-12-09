// MongoDB (raw crawled documents). Run:
//   docker exec -i mongo mongosh -u med -p change-me --authenticationDatabase admin --quiet medshortage < queries/mongo_queries.js
// (use the user/password from your .env)

print("=== Documents per raw collection ===");
db.getCollectionNames().forEach(c => print(c, db[c].countDocuments()));

print("=== Top US packagers among crawled labels ===");
db.dailymed_labels.aggregate([
  { $group: { _id: "$packager", labels: { $sum: 1 } } },
  { $sort: { labels: -1 } }, { $limit: 10 }
]).forEach(printjson);

print("=== Clinical trials by status ===");
db.clinical_trials.aggregate([
  { $group: { _id: "$status", trials: { $sum: 1 } } },
  { $sort: { trials: -1 } }
]).forEach(printjson);

print("=== Image storage by content type ===");
db.dailymed_media.aggregate([
  { $group: { _id: "$content_type", images: { $sum: 1 }, mb: { $sum: { $divide: ["$size_bytes", 1048576] } } } }
]).forEach(printjson);
