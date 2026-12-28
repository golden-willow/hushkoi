import Foundation
import Vision
import ImageIO

struct Observation: Encodable {
    let text: String
    let box: [Double]
    let score: Float
    let glyphs: [[Double]]?
}

struct Result: Encodable {
    let lines: [Observation]
    let codes: [Observation]
}

func normalized(_ r: CGRect) -> [Double] {
    [r.minX, 1 - r.maxY, r.maxX, 1 - r.minY]
}

do {
    let source = FileHandle.standardInput.readDataToEndOfFile()
    let handler = VNImageRequestHandler(data: source, orientation: .up)
    let barcode = VNDetectBarcodesRequest()
    var lines: [Observation] = []
    if CommandLine.arguments.contains("--text") {
        let request = VNRecognizeTextRequest()
        request.recognitionLevel = .accurate
        request.recognitionLanguages = ["en-US"]
        request.usesLanguageCorrection = false
        // OCR failures should not prevent a code scan.
        try handler.perform([request])
        lines = (request.results ?? []).compactMap { line in
            guard let best = line.topCandidates(1).first else { return nil }
            let value = best.string
            var glyphs: [[Double]] = []
            var start = value.startIndex
            for scalar in value.unicodeScalars {
                let end = value.unicodeScalars.index(after: start)
                let box = (try? best.boundingBox(for: start..<end))?.boundingBox ?? line.boundingBox
                glyphs.append(normalized(box))
                start = end
                _ = scalar
            }
            return Observation(text: value, box: normalized(line.boundingBox), score: best.confidence, glyphs: glyphs)
        }
    }
    try handler.perform([barcode])
    let codes = (barcode.results ?? []).map {
        Observation(text: $0.symbology == .qr ? "qr" : "barcode",
                    box: normalized($0.boundingBox), score: $0.confidence, glyphs: nil)
    }
    FileHandle.standardOutput.write(try JSONEncoder().encode(Result(lines: lines, codes: codes)))
} catch {
    // Never write OCR error descriptions or image data to the terminal.
    exit(1)
}
