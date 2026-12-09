// A document keeps at most about this many captures. The cap is applied once, to the whole set of capture
// fields, never to a single field, so that they always describe the same captures: when the document already holds
// MAX_CAPTURES captures, none of the incoming capture values is added to any capture field, otherwise all of them
// are (the indexer limits how many captures it sends for a document, so a document ends up with fewer than twice
// MAX_CAPTURES). See pages/schema-redesign-decisions.md.
var MAX_CAPTURES = 100

// Fields that hold one or more values for each capture, computed by the indexer.
var CAPTURE_FIELDS = ["collections", "urlTokens", "surts", "surtTimestampCollection", "capturedTimestamps",
                      "attributeHashDay", "surtDomains"]

// https://stackoverflow.com/questions/9512084/how-can-i-modify-the-solr-update-handler-to-not-simply-overwrite-existing-docume
function removeDuplicates(arr) {
    var hash = {}, result = [];
    for ( var i = 0, l = arr.length; i < l; i++ ) {
        if ( !hash.hasOwnProperty(arr[i]) ) { //it works with objects! in FF, at least
            hash[ arr[i] ] = true;
            result.push(arr[i]);
        }
    }
    return result;
}

// Values of a multivalued field as a JS array of strings (the values of a SolrInputField, or the stored values of
// an indexed document). The attributeHashDay values are 63-bit numbers: they must only ever be handled as strings
// here, never as JS numbers (doubles only hold 53 bits).
function toStrings(values) {
  if (values == null)
    return []
  return Java.from(values).map(function(value) { return String(value) })
}

// Dates are stored by Solr as epoch milliseconds, but the incoming documents carry ISO dates. Both are written in
// the same ISO form, so that the same instant is never added twice.
function normalizeDate(value) {
  var millis = /^-?[0-9]+$/.test(value) ? Number(value) : Date.parse(value)
  return new Date(millis).toISOString()
}

function normalizeValue(field, value) {
  return field == "capturedTimestamps" ? normalizeDate(value) : value
}

function processAdd(cmd) {

  if (cmd.overwrite){
    // logger.info("overwrite is on, skipping script")
    return;
  }
  // logger.info("overwrite is off, processing script")


  var toRemove = ["type", "surtOldest", "collectionOldest", "title", "content", "metadata"]
  var toRemoveTS = ["dateOldest"]
  var toRemoveTSIfSmaller = ["dateLatest"]

  var toConcat = ["inlinkAnchorsInternal", "inlinkAnchorsExternal"]
  var toAddMultiValue = CAPTURE_FIELDS
  var toSum = ["inlinksInternal", "inlinksExternal", "captureCount"]

  doc = cmd.solrDoc;
  var docId = doc.getFieldValue("id");

  var Term = Java.type("org.apache.lucene.index.Term");
  var TermObject = new Term("id", docId);

  var previousDocId = req.getSearcher().getFirstMatch(TermObject);
  //remove duplicates in incoming data
  toAddMultiValue.forEach(function(field) {
    try {
      var values = toStrings(doc.getFieldValues(field)).map(function(value) { return normalizeValue(field, value) })
      values = removeDuplicates(values)
      doc.removeField(field)
      for (var i = 0; i < values.length; i++)
        doc.addField(field, values[i])
    } catch (error){
      logger.info(error)
    }
  });


  //document exists
  if (previousDocId != -1) {


    var previousDoc = req.getSearcher().doc(previousDocId);
    var previousTimestamp = previousDoc.get("dateOldest")

    // the document already holds all the captures it is allowed to keep
    var capturesFull = previousDoc.getValues("surtTimestampCollection").length >= MAX_CAPTURES

    var currentTimestamp = Date.parse(doc.getFieldValue("dateOldest"))

    var parsedCollection = []
    for (var i = 0; i < previousDoc.getValues("collections").length; i++)
      parsedCollection.push("collections", previousDoc.getValues("collections")[i])

    var collection = doc.getFieldValue("collection")


    //incoming timestamp is older
    if (currentTimestamp < previousTimestamp){
      //logger.info("older: replace")
    } else {
      toRemove.forEach(function(field) {
        doc.removeField(field)
        doc.addField(field, previousDoc.get(field))
      });
      toRemoveTS.forEach(function(field) {
        var ts = new Date(Number(previousDoc.get(field))).toISOString()
        doc.removeField(field)
        doc.addField(field, ts)
      });
    }

    //collection was already parsed
    if (parsedCollection.indexOf(collection) != -1){
      //logger.info("collection parsed")
      toAddMultiValue.forEach(function(field) {
        doc.removeField(field)
      });
      toSum.forEach(function(field) {
        doc.removeField(field)
      });
      toConcat.forEach(function(field) {
        doc.removeField(field)
      });
    }

    // this code could be simpler, but as it is, it makes it obvious which values are added
    toAddMultiValue.forEach(function(field) {
      try {
        //values that are already in the index
        var oldValues = toStrings(previousDoc.getValues(field)).map(function(value) { return normalizeValue(field, value) })
        //new values to add. None if the document already holds MAX_CAPTURES captures: the capture fields are only
        //ever extended together, or not at all
        var newValues = capturesFull ? [] : toStrings(doc.getFieldValues(field))
        //remove all values in the new document to add, so we can add only the ones we want
        doc.removeField(field)
        var seen = {}

        //Prioritise adding values that are in the index already
        oldValues.forEach(function(value) {
          if (!seen.hasOwnProperty(value)) {
            seen[value] = true
            doc.addField(field, value)
          }
        })
        newValues.forEach(function(value) {
          //check if value is in the index already
          if (!seen.hasOwnProperty(value)) {
            seen[value] = true
            doc.addField(field, value)
          }
        })

      } catch (error){
        logger.info(error)
      }
      //logger.info(doc.getFieldValue(field));
    });

    toSum.forEach(function(field) {
      var sumValue = Number(previousDoc.get(field)) + Number(doc.getFieldValue(field));
      doc.removeField(field)
      doc.addField(field, sumValue)
    });

    toConcat.forEach(function(field) {
      var sumValue = previousDoc.get(field) + " " + doc.getFieldValue(field);
      doc.removeField(field)
      doc.addField(field, sumValue.trim())
    });

    toRemoveTSIfSmaller.forEach(function(field) {
        var oldTs = new Date(Number(previousDoc.get(field)))
        var newTs = new Date(doc.getFieldValue(field))
        if (oldTs < newTs)
          ts = newTs.toISOString()
        else
          ts = oldTs.toISOString()
        doc.removeField(field)
        doc.addField(field, ts)
      });

      //compute timerange
      var timestampOldest = Date.parse(doc.getFieldValue("dateOldest"))
      var timestampLatest = Date.parse(doc.getFieldValue("dateLatest"))

      // compute the timerange in seconds
      var timerange = (timestampLatest - timestampOldest) / 1000
      doc.removeField("timeRange")
      doc.addField("timeRange", timerange)
  }

  // derive surtDomainOldest from the (possibly just-merged) surtOldest value: the host section, everything up to and
  // including the first ")". The SURT of a URL without a path has no ")" ("(pt,fccn,"): the host section is then the
  // SURT closed with ")". Runs for brand new documents too, not just merges.
  var finalSurtOldest = doc.getFieldValue("surtOldest")
  if (finalSurtOldest && String(finalSurtOldest).indexOf("(") === 0) {
    var oldestSurt = String(finalSurtOldest)
    var closingParenIndex = oldestSurt.indexOf(")")
    var surtDomain = closingParenIndex !== -1 ? oldestSurt.substring(0, closingParenIndex + 1)
      : (oldestSurt.charAt(oldestSurt.length - 1) === "," ? oldestSurt + ")" : oldestSurt + ",)")
    doc.removeField("surtDomainOldest")
    doc.addField("surtDomainOldest", surtDomain)
  }

  cmd.overwrite = true
}

function processDelete(cmd) {
  // no-op
}

function processMergeIndexes(cmd) {
  // no-op
}

function processCommit(cmd) {
  // no-op
}

function processRollback(cmd) {
  // no-op
}

function finish() {
  // no-op
}
